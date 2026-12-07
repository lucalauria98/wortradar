"""Background worker: links -> catalog songs -> lyrics -> words -> translations.

Song status flow (catalog, language independent):
  pending --ISRC + lyrics search--> lyrics | missing
  missing --user pastes text--> lyrics
  lyrics  --tokenize--> ready (words stored)
Translation is a separate job per song and target language (song_translations),
done once and shared by every collection that contains the song.
Lyrics are searched for all songs first, so missing ones show up early.
"""

from __future__ import annotations

import json
import threading
import time
import traceback

from core import pg, profiling

from . import db, lyrics, sources, textproc, translate

_wake = threading.Event()
_status = {"task": None, "error": None}


def status() -> dict:
    ok, info = translate.llm_available()
    return {**_status, "ollama_ok": ok, "ollama": info, "llm_ok": ok, "llm": info}


def wake() -> None:
    _wake.set()


_saved_task: list = []


def _wait_hook(msg: str | None) -> None:
    """Wartezeit des Sprachmodells in der Statusleiste anzeigen und danach die vorige Aufgabe wiederherstellen."""
    if msg is None:
        if _saved_task:
            _status["task"] = _saved_task.pop()
    else:
        if not _saved_task:
            _saved_task.append(_status["task"])
        _status["task"] = msg


def start() -> None:
    translate.STATUS_HOOK = _wait_hook
    threading.Thread(target=_loop, name="pipeline", daemon=True).start()


def _loop() -> None:
    pg.mark_worker_thread()  # nutzerübergreifend: Import, Lyrics und Übersetzung für alle Sammlungen
    while True:
        try:
            t0 = time.perf_counter()
            did_work = _step()
            if did_work and profiling.ENABLED:
                print(f"[profil] Worker: {_status['task']} · {(time.perf_counter() - t0) * 1000:.0f} ms", flush=True)
            _status["error"] = None
        except translate.LLMError as e:
            _status["error"] = f"Übersetzung: {e}"
            did_work = False
        except Exception as e:  # keep the worker alive, surface the error in the UI
            traceback.print_exc()
            _status["error"] = str(e)
            did_work = False
        _status["task"] = None
        if not did_work:
            _wake.wait(timeout=10)
            _wake.clear()


# oldest request first: order by when a song was added to its first collection
_FIRST_ADDED = "(SELECT MIN(ps.added_at) FROM playlist_songs ps WHERE ps.song_id = s.id)"


def _step() -> bool:
    conn = db.connect()
    pl = conn.execute("SELECT * FROM playlists WHERE status = 'new' ORDER BY created_at LIMIT 1").fetchone()
    if pl:
        import_playlist(pl["id"])
        return True
    song = conn.execute(f"SELECT s.* FROM songs s WHERE s.status = 'pending' ORDER BY {_FIRST_ADDED} LIMIT 1").fetchone()
    if song:
        prepare_song(song["id"])
        return True
    line = conn.execute("SELECT line_id FROM occurrences WHERE morph IS NULL OR role IS NULL LIMIT 1").fetchone()
    if line:
        backfill_morph(line["line_id"])
        return True
    song = conn.execute(f"SELECT s.* FROM songs s WHERE s.status = 'lyrics' ORDER BY {_FIRST_ADDED} LIMIT 1").fetchone()
    if song:
        build_words(song["id"])
        return True
    job = conn.execute(
        f"SELECT st.song_id, st.target_lang FROM song_translations st JOIN songs s ON s.id = st.song_id "
        f"WHERE st.status = 'queued' AND s.status = 'ready' ORDER BY {_FIRST_ADDED} LIMIT 1"
    ).fetchone()
    if not job:
        return False
    ok, info = translate.llm_available()
    if not ok:
        _status["error"] = info
        return False
    translate_song(job["song_id"], job["target_lang"])
    return True


# --- collections and catalog -----------------------------------------------------


def import_playlist(playlist_id: str) -> None:
    """Read a playlist/album link (slow sources like YouTube playlists run here, in the worker)."""
    conn = db.connect()
    pl = conn.execute("SELECT * FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
    _status["task"] = "Playlist wird gelesen …"
    try:
        found = sources.resolve(pl["source_url"])
    except Exception as e:
        with db.tx() as c:
            c.execute("UPDATE playlists SET status = 'error', error = ? WHERE id = ?", (str(e), playlist_id))
        return
    if not found.tracks:
        with db.tx() as c:
            c.execute("UPDATE playlists SET status = 'error', error = ? WHERE id = ?", ("Keine Titel gefunden", playlist_id))
        return
    add_tracks(playlist_id, found.tracks)
    with db.tx() as c:
        c.execute("UPDATE playlists SET status = 'imported', title = COALESCE(title, ?) WHERE id = ?",
                  (found.title or "Playlist", playlist_id))


def create_playlist(title: str | None, target_lang: str, source_url: str = "", status: str = "imported") -> str:
    pid = db.new_id()
    with db.tx() as c:
        c.execute(
            "INSERT INTO playlists(id, source_url, title, target_lang, status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (pid, source_url, title, target_lang, status, db.now()),
        )
    return pid


def default_playlist(target_lang: str) -> str:
    """"Meine Songs": where single songs go when no collection is chosen."""
    row = db.connect().execute(
        "SELECT id FROM playlists WHERE source_url = '' AND title = 'Meine Songs' AND target_lang = ?", (target_lang,)
    ).fetchone()
    return row["id"] if row else create_playlist("Meine Songs", target_lang)


def add_tracks(playlist_id: str, refs: list[sources.TrackRef]) -> list[str]:
    """Put songs into a collection. Songs already in the catalog are reused, never fetched twice."""
    ids = []
    with db.tx() as c:
        tgt = c.execute("SELECT target_lang FROM playlists WHERE id = ?", (playlist_id,)).fetchone()["target_lang"]
        pos = c.execute("SELECT COALESCE(MAX(position), 0) FROM playlist_songs WHERE playlist_id = ?",
                        (playlist_id,)).fetchone()[0]
        for ref in refs:
            if not (ref.title or "").strip():
                continue
            song_id = _find_song(c, ref) or _create_song(c, ref)
            if c.execute("SELECT 1 FROM playlist_songs WHERE playlist_id = ? AND song_id = ?",
                         (playlist_id, song_id)).fetchone():
                continue
            pos += 1
            c.execute("INSERT INTO playlist_songs(playlist_id, song_id, position, added_at) VALUES (?, ?, ?, ?)",
                      (playlist_id, song_id, pos, db.now()))
            c.execute("INSERT OR IGNORE INTO song_translations(song_id, target_lang, status, updated_at) "
                      "VALUES (?, ?, 'queued', ?)", (song_id, tgt, db.now()))
            ids.append(song_id)
    wake()
    return ids


def _find_song(c, ref: sources.TrackRef) -> str | None:
    if ref.isrc:
        row = c.execute("SELECT song_id FROM song_isrcs WHERE isrc = ?", (ref.isrc,)).fetchone()
        if row:
            return row["song_id"]
    row = c.execute("SELECT id FROM songs WHERE match_key = ? ORDER BY created_at LIMIT 1",
                    (textproc.song_key(ref.artist, ref.title),)).fetchone()
    return row["id"] if row else None


def _create_song(c, ref: sources.TrackRef) -> str:
    sid = db.new_id()
    c.execute(
        "INSERT INTO songs(id, title, artist, isrc, match_key, cover, video_id, credits, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
        (sid, ref.title.strip(), ref.artist, ref.isrc, textproc.song_key(ref.artist, ref.title), ref.cover,
         ref.video_id, json.dumps(ref.credits, ensure_ascii=False), db.now(), db.now()),
    )
    if ref.isrc:
        c.execute("INSERT OR IGNORE INTO song_isrcs(isrc, song_id) VALUES (?, ?)", (ref.isrc, sid))
    return sid


def _merge(duplicate: str, into: str) -> None:
    """Two catalog entries turned out to be the same recording: keep one."""
    with db.tx() as c:
        # Umhängen, außer der Zielsong steht dort schon (dann bleibt der Eintrag des Ziels)
        for table, other in (("playlist_songs", "playlist_id"), ("song_translations", "target_lang")):
            c.execute(
                f"UPDATE {table} t SET song_id = ? WHERE t.song_id = ? AND NOT EXISTS "
                f"(SELECT 1 FROM {table} x WHERE x.song_id = ? AND x.{other} = t.{other})",
                (into, duplicate, into),
            )
            c.execute(f"DELETE FROM {table} WHERE song_id = ?", (duplicate,))
        c.execute("DELETE FROM songs WHERE id = ?", (duplicate,))


def prepare_song(song_id: str) -> None:
    """Complete a new catalog song: ISRC (to recognise it later), then the lyrics."""
    song = db.connect().execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
    _status["task"] = f"Text suchen: {song['title']}"
    if not song["isrc"]:
        ref = sources.enrich(sources.TrackRef(song["title"], song["artist"]))
        if ref.isrc:
            other = db.connect().execute("SELECT song_id FROM song_isrcs WHERE isrc = ?", (ref.isrc,)).fetchone()
            if other and other["song_id"] != song_id:
                _merge(song_id, other["song_id"])
                return
            with db.tx() as c:
                c.execute("UPDATE songs SET isrc = ?, cover = COALESCE(cover, ?) WHERE id = ?", (ref.isrc, ref.cover, song_id))
                c.execute("INSERT OR IGNORE INTO song_isrcs(isrc, song_id) VALUES (?, ?)", (ref.isrc, song_id))
    found = lyrics.find_lyrics(song["title"], json.loads(song["credits"] or "[]"), song["video_id"], artist=song["artist"])
    with db.tx() as c:
        if found:
            c.execute(
                "UPDATE songs SET lyrics = ?, lyrics_source = ?, original_artist = ?, status = 'lyrics', updated_at = ? WHERE id = ?",
                (found.text, found.source, found.artist, db.now(), song_id),
            )
        else:
            c.execute("UPDATE songs SET status = 'missing', updated_at = ? WHERE id = ?", (db.now(), song_id))


search_lyrics = prepare_song  # old name


def set_manual_lyrics(song_id: str, text: str) -> None:
    """New lyrics; build_words rebuilds the words and keeps corrections of unchanged lines."""
    with db.tx() as c:
        c.execute(
            "UPDATE songs SET lyrics = ?, lyrics_source = 'manual', original_artist = NULL, status = 'lyrics', "
            "error = NULL, updated_at = ? WHERE id = ?",
            (text, db.now(), song_id),
        )
    wake()


def display_status(song_status: str, translation_status: str | None) -> str:
    """One status for the UI: the catalog song's state, then its translation into the collection's language."""
    if song_status != "ready":
        return song_status
    return {"done": "ready", "error": "error"}.get(translation_status or "", "translating")


# --- words ------------------------------------------------------------------


def build_words(song_id: str) -> None:
    """Split the lyrics into lines and tokens; every token becomes an occurrence of a word."""
    conn = db.connect()
    song = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
    _status["task"] = f"Wörter erfassen: {song['title']}"
    lines = textproc.clean_lyrics(song["lyrics"] or "")
    song_lang = _song_language(song, "\n".join(lines))
    if song_lang not in _loaded_models:
        _status["task"] = f"Sprachmodell laden ({textproc.LANGS.get(song_lang, song_lang)}, beim ersten Mal Download) …"
        textproc.spacy_model(song_lang)
        _loaded_models.add(song_lang)
        _status["task"] = f"Wörter erfassen: {song['title']}"
    # analyse first (slow: spaCy), then write in one short transaction
    plan = []   # pro Zeile: (Text, Sprache, [(Token, Analyse, Rolle, Wortform)])
    forms_by_lang: dict[str, set[str]] = {}
    for text in lines:
        lang = textproc.line_language(text, song_lang)
        tokens = textproc.tokenize(text, lang)
        notes = textproc.analyse(text, tokens, lang)
        items = []
        for tok, a in zip(tokens, notes):
            role = textproc.function_role(tok.idx, tokens, notes, lang) or ""
            form = role or tok.form  # small words: one card per role ("si#man")
            items.append((tok, a, role, form))
            forms_by_lang.setdefault(lang, set()).add(form)
        plan.append((text, lang, items))
    with db.tx() as c:
        kept_words, kept_lines = _user_corrections(c, song_id)
        c.execute("DELETE FROM lines WHERE song_id = ?", (song_id,))
        word_ids = _word_ids(c, forms_by_lang)
        now = db.now()
        line_rows, occ_rows, ot_rows, lt_rows = [], [], [], []
        for idx, (text, lang, items) in enumerate(plan):
            line_id = db.new_id()
            line_rows.append((line_id, song_id, idx, text, lang))
            for tok, a, role, form in items:
                occ_id = db.new_id()
                occ_rows.append((occ_id, word_ids[(lang, form)], song_id, line_id, tok.idx, tok.start, tok.end,
                                 tok.surface, a.lemma, a.pos, a.morph, role, a.head))
                for tgt, meaning, t_lemma, note, phrase in kept_words.get((text, tok.idx, tok.surface), []):
                    ot_rows.append((occ_id, tgt, meaning, t_lemma, note, phrase, now))
            for tgt, translation in kept_lines.get(text, []):
                lt_rows.append((line_id, tgt, translation, now))
        # Reihenfolge wegen der Fremdschlüssel: Zeilen -> Vorkommen -> Übersetzungen; je Tabelle wenige Roundtrips
        c.executemany("INSERT INTO lines(id, song_id, idx, text, lang) VALUES (?, ?, ?, ?, ?)", line_rows)
        c.executemany(
            "INSERT INTO occurrences(id, word_id, song_id, line_id, token_idx, char_start, char_end, surface, "
            "lemma, pos, morph, role, head_idx) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", occ_rows)
        c.executemany(
            "INSERT INTO occurrence_translations(occurrence_id, target_lang, meaning, lemma, note, phrase, source, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, 'user', ?)", ot_rows)
        c.executemany(
            "INSERT INTO line_translations(line_id, target_lang, text, source, updated_at) VALUES (?, ?, ?, 'user', ?)",
            lt_rows)
        c.execute(
            "UPDATE songs SET source_lang = ?, status = 'ready', updated_at = ? WHERE id = ?",
            (song_lang, db.now(), song_id),
        )
        # new or changed lines need translating in every language the song is used in
        c.execute("UPDATE song_translations SET status = 'queued', updated_at = ? WHERE song_id = ?", (db.now(), song_id))
    report = coverage(song_id)
    if not report["complete"]:
        with db.tx() as c:
            c.execute(
                "UPDATE songs SET status = 'error', error = ? WHERE id = ?",
                (f"Abdeckung unvollständig: {report['mapped']}/{report['tokens']} Wörter", song_id),
            )


def _user_corrections(c, song_id: str) -> tuple[dict, dict]:
    """User corrections of a song, keyed by line text (+ token), to survive a lyrics edit."""
    words: dict[tuple, list] = {}
    for r in c.execute(
        "SELECT l.text, o.token_idx, o.surface, ot.target_lang, ot.meaning, ot.lemma, ot.note, ot.phrase "
        "FROM occurrence_translations ot JOIN occurrences o ON o.id = ot.occurrence_id "
        "JOIN lines l ON l.id = o.line_id WHERE o.song_id = ? AND ot.source = 'user'",
        (song_id,),
    ):
        words.setdefault((r["text"], r["token_idx"], r["surface"]), []).append(
            (r["target_lang"], r["meaning"], r["lemma"], r["note"], r["phrase"])
        )
    lines: dict[str, list] = {}
    for r in c.execute(
        "SELECT l.text, lt.target_lang, lt.text AS translation FROM line_translations lt "
        "JOIN lines l ON l.id = lt.line_id WHERE l.song_id = ? AND lt.source = 'user'",
        (song_id,),
    ):
        pair = (r["target_lang"], r["translation"])
        if pair not in lines.setdefault(r["text"], []):
            lines[r["text"]].append(pair)
    return words, lines


_loaded_models: set[str] = set()
DEFAULT_LANG = "it"


def _song_language(song, text: str) -> str:
    """Detected language; if unsure (very short text) follow the playlist's other songs."""
    lang = textproc.detect_language(text, min_confidence=0.6)
    if lang:
        return lang
    row = db.connect().execute(
        """
        SELECT s.source_lang, COUNT(*) AS n FROM songs s JOIN playlist_songs ps ON ps.song_id = s.id
        WHERE ps.playlist_id IN (SELECT playlist_id FROM playlist_songs WHERE song_id = ?)
          AND s.source_lang IS NOT NULL
        GROUP BY s.source_lang ORDER BY n DESC LIMIT 1
        """,
        (song["id"],),
    ).fetchone()
    return row["source_lang"] if row else DEFAULT_LANG


def _word_ids(c, forms_by_lang: dict[str, set[str]]) -> dict[tuple[str, str], str]:
    """(Sprache, Form) -> Wort-ID für alle Formen auf einmal: vorhandene lesen, fehlende in einem Zug anlegen."""
    ids: dict[tuple[str, str], str] = {}
    for lang, forms in forms_by_lang.items():
        forms = sorted(forms)
        if not forms:
            continue
        for r in c.execute("SELECT id, form FROM words WHERE lang = ? AND form = ANY(?)", (lang, forms)):
            ids[(lang, r["form"])] = r["id"]
        missing = [f for f in forms if (lang, f) not in ids]
        if missing:
            now = db.now()
            c.executemany("INSERT INTO words(id, lang, form, created_at) VALUES (?, ?, ?, ?) "
                          "ON CONFLICT (lang, form) DO NOTHING", [(db.new_id(), lang, f, now) for f in missing])
            for r in c.execute("SELECT id, form FROM words WHERE lang = ? AND form = ANY(?)", (lang, missing)):
                ids[(lang, r["form"])] = r["id"]
    return ids


def _word_id(c, lang: str, form: str) -> str:
    row = c.execute("SELECT id FROM words WHERE lang = ? AND form = ?", (lang, form)).fetchone()
    if row:
        return row["id"]
    wid = db.new_id()
    c.execute("INSERT INTO words(id, lang, form, created_at) VALUES (?, ?, ?, ?)", (wid, lang, form, db.now()))
    return wid


def backfill_morph(line_id: str) -> None:
    """Analyse words stored before morphology/roles existed (all lines of that song).

    Small words move to their role card ("si" -> "si#man"); see _carry_over_cards for the learning state.
    """
    conn = db.connect()
    song_id = conn.execute("SELECT song_id FROM lines WHERE id = ?", (line_id,)).fetchone()["song_id"]
    _status["task"] = "Grammatik ergänzen …"
    tgts = [r[0] for r in conn.execute("SELECT DISTINCT target_lang FROM song_translations WHERE song_id = ?", (song_id,))]
    for line in conn.execute("SELECT * FROM lines WHERE song_id = ?", (song_id,)).fetchall():
        tokens = textproc.tokenize(line["text"], line["lang"])
        notes = textproc.analyse(line["text"], tokens, line["lang"])
        with db.tx() as c:
            for tok, a in zip(tokens, notes):
                role = textproc.function_role(tok.idx, tokens, notes, line["lang"]) or ""
                c.execute(
                    "UPDATE occurrences SET morph = ?, role = ?, head_idx = ? WHERE line_id = ? AND token_idx = ?",
                    (a.morph or "", role, a.head, line["id"], tok.idx),
                )
                if not role:
                    continue
                word_id = _word_id(c, line["lang"], role)
                c.execute("UPDATE occurrences SET word_id = ? WHERE line_id = ? AND token_idx = ?",
                          (word_id, line["id"], tok.idx))
                for tgt in tgts:  # the role card exists wherever the word is already translated
                    if c.execute(
                        "SELECT 1 FROM occurrence_translations ot JOIN occurrences o ON o.id = ot.occurrence_id "
                        "WHERE o.line_id = ? AND o.token_idx = ? AND ot.target_lang = ?", (line["id"], tok.idx, tgt)
                    ).fetchone():
                        c.execute("INSERT OR IGNORE INTO cards(id, word_id, target_lang, created_at) VALUES (?, ?, ?, ?)",
                                  (db.new_id(), word_id, tgt, db.now()))
    with db.tx() as c:
        _carry_over_cards(c)


def _carry_over_cards(c) -> None:
    """A small word you already practised ("si") keeps its learning state: its card moves to the role
    it was mostly used in ("si#refl"); the other roles start as new cards."""
    old = c.execute(
        """
        SELECT cards.id, cards.word_id, cards.target_lang, w.lang, w.form FROM cards
        JOIN words w ON w.id = cards.word_id
        WHERE w.form NOT LIKE '%#%'
          AND EXISTS (SELECT 1 FROM card_states cs WHERE cs.card_id = cards.id)
          AND NOT EXISTS (SELECT 1 FROM occurrences o WHERE o.word_id = cards.word_id)
        """
    ).fetchall()
    for card in old:
        base = textproc.ROLE_BASE_IT.get(card["form"], card["form"])
        best = c.execute(
            """
            SELECT w.id, COUNT(o.id) AS n FROM words w JOIN occurrences o ON o.word_id = w.id
            WHERE w.lang = ? AND w.form LIKE ? GROUP BY w.id ORDER BY n DESC LIMIT 1
            """,
            (card["lang"], base + "#%"),
        ).fetchone()
        if not best:
            continue
        target = c.execute("SELECT id FROM cards WHERE word_id = ? AND target_lang = ?",
                           (best["id"], card["target_lang"])).fetchone()
        if target:
            if c.execute("SELECT 1 FROM card_states WHERE card_id = ?", (target["id"],)).fetchone():
                continue  # the role card is already being learnt: leave both alone
            c.execute("DELETE FROM cards WHERE id = ?", (target["id"],))
        c.execute("UPDATE cards SET word_id = ? WHERE id = ?", (best["id"], card["id"]))


def coverage_check(lyrics: str | None, lines, occurrences) -> dict:
    """Re-tokenize the stored lines and check that every token is stored as an occurrence.

    lines: Zeilen mit id/text/lang (in Reihenfolge); occurrences: Zeilen mit line_id/token_idx/surface."""
    expected_lines = textproc.clean_lyrics(lyrics or "")
    stored: dict[str, dict[int, str]] = {}
    for r in occurrences:
        stored.setdefault(r["line_id"], {})[r["token_idx"]] = r["surface"]
    missing = []
    total = 0
    for line in lines:
        tokens = textproc.tokenize(line["text"], line["lang"])
        total += len(tokens)
        have = stored.get(line["id"], {})
        missing += [t.surface for t in tokens if have.get(t.idx) != t.surface]
    mapped = len(occurrences)
    complete = [l["text"] for l in lines] == expected_lines and not missing and mapped == total
    return {"tokens": total, "mapped": mapped, "missing": missing, "complete": complete}


def coverage(song_id: str) -> dict:
    """Re-tokenize the stored lyrics and check that every token is stored as an occurrence (3 Abfragen)."""
    conn = db.connect()
    song = conn.execute("SELECT lyrics FROM songs WHERE id = ?", (song_id,)).fetchone()
    lines = conn.execute("SELECT id, text, lang FROM lines WHERE song_id = ? ORDER BY idx", (song_id,)).fetchall()
    occurrences = conn.execute("SELECT line_id, token_idx, surface FROM occurrences WHERE song_id = ?",
                               (song_id,)).fetchall()
    return coverage_check(song["lyrics"], lines, occurrences)


# --- translation ------------------------------------------------------------


def translate_song(song_id: str, tgt: str | None = None) -> None:
    """Translate the song's missing lines/words into tgt (default: every queued language)."""
    conn = db.connect()
    if tgt is None:
        for r in conn.execute("SELECT target_lang FROM song_translations WHERE song_id = ? AND status = 'queued'",
                              (song_id,)).fetchall():
            translate_song(song_id, r["target_lang"])
        return
    song = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
    lines = conn.execute("SELECT * FROM lines WHERE song_id = ? ORDER BY idx", (song_id,)).fetchall()
    # alle Vorkommen des Songs einmal laden (statt je Zeile eine Abfrage)
    occs_by_line: dict[str, list] = {}
    for o in conn.execute("SELECT * FROM occurrences WHERE song_id = ? ORDER BY line_id, token_idx", (song_id,)):
        occs_by_line.setdefault(o["line_id"], []).append(o)
    # a line is done when it has a translation and every word has a meaning
    done = {
        r["id"]
        for r in conn.execute(
            """
            SELECT l.id FROM lines l
            WHERE l.song_id = ?
              AND EXISTS (SELECT 1 FROM line_translations lt WHERE lt.line_id = l.id AND lt.target_lang = ?)
              AND NOT EXISTS (
                  SELECT 1 FROM occurrences o
                  LEFT JOIN occurrence_translations ot ON ot.occurrence_id = o.id AND ot.target_lang = ?
                  WHERE o.line_id = l.id AND ot.occurrence_id IS NULL)
            """,
            (song_id, tgt, tgt),
        )
    }
    # repeated lines (choruses) are translated once and shared
    by_text: dict[str, list] = {}
    for line in lines:
        by_text.setdefault(line["text"], []).append(line)
    todo = [text for text, group in by_text.items() if any(l["id"] not in done for l in group)]
    if todo:
        _status["task"] = f"Übersetzen: {song['title']} (Zeilen)"
        line_tr = dict(zip(todo, translate.translate_lines(
            [l["text"] for l in lines], todo, song["source_lang"] or "it", tgt,
            song=song["title"], artist=song["original_artist"],
        )))

    step = translate.WORD_LINES_PER_CALL
    for k in range(0, len(todo), step):
        _status["task"] = f"Übersetzen: {song['title']} (Wörter {min(k + step, len(todo))}/{len(todo)})"
        texts = todo[k:k + step]
        first = [by_text[t][0] for t in texts]
        meanings = translate.translate_words(
            [{"line": l["text"], "lang": l["lang"], "translation": line_tr[l["text"]],
              "tokens": [o["surface"] for o in occs_by_line.get(l["id"], [])]} for l in first],
            tgt,
        )
        # the song may have vanished meanwhile (playlist deleted, lyrics replaced)
        if not conn.execute("SELECT 1 FROM songs WHERE id = ?", (song_id,)).fetchone():
            return
        with db.tx() as c:
            # Wurde der Text inzwischen neu erfasst (andere Zeilen-IDs), sind unsere Zeilen/Vorkommen veraltet:
            # nichts schreiben und den Song NICHT als fertig melden – build_words hat ihn neu eingereiht.
            live = {r["id"] for r in c.execute("SELECT id FROM lines WHERE song_id = ?", (song_id,))}
            if any(line["id"] not in live for t in texts for line in by_text[t]):
                return
            now = db.now()
            ot_rows, line_rows = [], []
            card_rows: dict[str, tuple] = {}     # eine Karte je Wort und Sprache
            for text, words in zip(texts, meanings):
                for line in by_text[text]:
                    for occ, meaning in zip(occs_by_line.get(line["id"], []), words):
                        lemma = textproc.choose_lemma(occ["lemma"], occ["pos"], occ["surface"], line["lang"])
                        note = textproc.form_note(occ["surface"], lemma, occ["pos"], line["lang"], tgt)
                        ot_rows.append((occ["id"], tgt, meaning, lemma, note, now))
                        card_rows.setdefault(occ["word_id"], (db.new_id(), occ["word_id"], tgt, now))
                    line_rows.append((line["id"], tgt, line_tr[text], now))
            c.executemany(
                "INSERT OR IGNORE INTO occurrence_translations(occurrence_id, target_lang, meaning, lemma, note, source, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'llm', ?)", ot_rows)
            c.executemany(
                "INSERT OR IGNORE INTO cards(id, word_id, target_lang, created_at) VALUES (?, ?, ?, ?)",
                list(card_rows.values()))
            c.executemany(  # never overwrite the user's own line translation
                "INSERT OR IGNORE INTO line_translations(line_id, target_lang, text, source, updated_at) "
                "VALUES (?, ?, ?, 'llm', ?)", line_rows)
    if todo:
        add_expressions(song_id, todo, song["source_lang"] or "it", tgt)
    with db.tx() as c:
        c.execute(
            "INSERT INTO song_translations(song_id, target_lang, status, updated_at) VALUES (?, ?, 'done', ?) "
            "ON CONFLICT(song_id, target_lang) DO UPDATE SET status = 'done', error = NULL, updated_at = excluded.updated_at",
            (song_id, tgt, db.now()),
        )


def add_expressions(song_id: str, texts: list[str], src: str, tgt: str) -> None:
    """Mark fixed expressions (intorno a me = um mich herum) on already translated words.

    Optional: if the model fails or is too slow, the song is simply ready without them.
    """
    conn = db.connect()
    title = conn.execute("SELECT title FROM songs WHERE id = ?", (song_id,)).fetchone()["title"]
    _status["task"] = f"Übersetzen: {title} (Redewendungen)"
    found = {
        text: [(e, m) for e, m in pairs if m and textproc.detect_language(m) == tgt]  # model sometimes answers in English
        for text, pairs in zip(texts, translate.find_expressions(texts, src, tgt))
    }
    with db.tx() as c:
        wanted = [l for l in c.execute("SELECT * FROM lines WHERE song_id = ?", (song_id,)).fetchall()
                  if found.get(l["text"])]
        if not wanted:
            return
        occs_by_line: dict[str, list] = {}   # alle übersetzten Vorkommen des Songs auf einmal
        for o in c.execute(
            "SELECT o.line_id, o.id, o.token_idx, o.pos, ot.meaning FROM occurrences o "
            "JOIN occurrence_translations ot ON ot.occurrence_id = o.id AND ot.target_lang = ? "
            "WHERE o.song_id = ? ORDER BY o.line_id, o.token_idx",
            (tgt, song_id),
        ):
            occs_by_line.setdefault(o["line_id"], []).append(o)
        updates = []
        for line in wanted:
            occs = occs_by_line.get(line["id"], [])
            tokens = textproc.tokenize(line["text"], line["lang"])
            if len(occs) != len(tokens):
                continue
            phrases = textproc.match_expressions(
                line["text"], tokens, line["lang"], found[line["text"]],
                meanings=[o["meaning"] for o in occs], pos=[o["pos"] for o in occs],
            )
            updates += [(phrases[o["token_idx"]], o["id"], tgt) for o in occs if o["token_idx"] in phrases]
        c.executemany(
            "UPDATE occurrence_translations SET phrase = ? "
            "WHERE occurrence_id = ? AND target_lang = ? AND source = 'llm' AND phrase IS NULL",
            updates,
        )
