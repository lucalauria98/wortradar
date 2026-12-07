"""JSON API + static web app. The frontend only talks to /api, so it can later
be wrapped as an iOS app unchanged."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core import auth, pg

from . import db, pipeline, sources, srs, textproc

STATIC = Path(__file__).parent / "static"

async def _nutzer(request: Request) -> None:
    """Login aus der gemeinsamen Session (web/main.py). Async, damit der Kontext
    an die synchronen Endpunkte weitergegeben wird."""
    user = request.session.get("user") if "session" in request.scope else None
    uid = user["id"] if user else None
    if uid is None and auth.is_configured():
        raise HTTPException(401, "Bitte anmelden")
    pg.set_user(uid or "local")


# Teil-App unter /songs (eingehängt in web/main.py, die auch den Worker startet)
app = FastAPI(title="WortRadar · Songs", dependencies=[Depends(_nutzer)])


def _playlist(playlist_id: str):
    pl = db.connect().execute("SELECT * FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
    if not pl:
        raise HTTPException(404, "Playlist nicht gefunden")
    return pl


def _song(song_id: str):
    """Songtexte sind urheberrechtlich geschützt: jeder sieht nur Songs aus seinen eigenen
    Sammlungen (playlist_songs ist per RLS auf den Nutzer gefiltert), nie den ganzen Katalog."""
    s = db.connect().execute(
        "SELECT s.* FROM songs s WHERE s.id = ? AND EXISTS (SELECT 1 FROM playlist_songs ps WHERE ps.song_id = s.id)",
        (song_id,),
    ).fetchone()
    if not s:
        raise HTTPException(404, "Song nicht gefunden")
    return s


def _song_playlists(song_id: str) -> list[dict]:
    return [dict(r) for r in db.connect().execute(
        "SELECT p.id, p.title, p.target_lang FROM playlist_songs ps JOIN playlists p ON p.id = ps.playlist_id "
        "WHERE ps.song_id = ? ORDER BY ps.added_at",
        (song_id,),
    )]


def _tgt(song_id: str, tgt: str | None) -> str:
    """The target language to show a catalog song in: asked for, else that of its first collection."""
    if tgt:
        return tgt
    pls = _song_playlists(song_id)
    return pls[0]["target_lang"] if pls else "de"


def _playlist_songs(playlist_id: str, tgt: str):
    return db.connect().execute(
        """
        SELECT s.*, ps.position, st.status AS tr_status FROM playlist_songs ps
        JOIN songs s ON s.id = ps.song_id
        LEFT JOIN song_translations st ON st.song_id = s.id AND st.target_lang = ?
        WHERE ps.playlist_id = ? ORDER BY ps.position
        """,
        (tgt, playlist_id),
    ).fetchall()


# --- workshop ---------------------------------------------------------------


class NewPlaylist(BaseModel):
    url: str
    target_lang: str = "de"


class Ref(BaseModel):
    """A song picked from the search results."""
    title: str
    artist: str | None = None
    isrc: str | None = None
    source: str = "deezer"
    source_id: str | None = None
    cover: str | None = None
    album: str | None = None


class Add(BaseModel):
    input: str | None = None     # a streaming link
    ref: Ref | None = None       # or a search result
    target_lang: str = "de"
    playlist_id: str | None = None


@app.get("/api/status")
def get_status():
    return pipeline.status()


@app.get("/api/languages")
def languages():
    return textproc.LANGS


@app.get("/api/playlists")
def list_playlists():
    conn = db.connect()
    playlists = conn.execute("SELECT * FROM playlists ORDER BY created_at DESC").fetchall()
    ids = [pl["id"] for pl in playlists]
    progress = srs.progress_many(ids)
    rows_by_pl: dict[str, list] = {pid: [] for pid in ids}
    if ids:
        marks = ",".join("?" * len(ids))
        for r in conn.execute(
            f"""
            SELECT ps.playlist_id, s.id, s.status, st.status AS tr_status
            FROM playlist_songs ps JOIN songs s ON s.id = ps.song_id
            LEFT JOIN playlists p ON p.id = ps.playlist_id
            LEFT JOIN song_translations st ON st.song_id = s.id AND st.target_lang = p.target_lang
            WHERE ps.playlist_id IN ({marks})
            """,
            ids,
        ):
            rows_by_pl[r["playlist_id"]].append(r)
    out = []
    for pl in playlists:
        rows = rows_by_pl.get(pl["id"], [])
        counts: dict[str, int] = {}
        for r in rows:
            st = pipeline.display_status(r["status"], r["tr_status"])
            counts[st] = counts.get(st, 0) + 1
        out.append({**dict(pl), "counts": counts, "songs": len(rows),
                    "progress": progress.get(pl["id"], {})})
    return out


@app.get("/api/search")
def search(q: str):
    """Songs matching a text (title and/or artist), with cover, to pick from."""
    if len(q.strip()) < 2:
        return []
    try:
        return [r.__dict__ for r in sources.search(q.strip())]
    except sources.SourceError as e:
        raise HTTPException(502, str(e))


@app.post("/api/add")
def add(body: Add):
    """Add a song or playlist: a search result, or a Spotify/Apple Music/YouTube/Deezer link.

    Single songs go into the given collection or "Meine Songs"; a playlist/album link
    becomes its own collection (or is appended to the given one).
    """
    if body.target_lang not in textproc.LANGS:
        raise HTTPException(400, "Unbekannte Zielsprache")
    if body.playlist_id:
        pl = _playlist(body.playlist_id)
        tgt = pl["target_lang"]
    else:
        tgt = body.target_lang
    if body.ref:
        pid = body.playlist_id or pipeline.default_playlist(tgt)
        pipeline.add_tracks(pid, [sources.TrackRef(**body.ref.model_dump())])
        return {"playlist_id": pid, "added": 1, "kind": "track"}
    link = (body.input or "").strip()
    if not sources.is_link(link):
        raise HTTPException(400, "Bitte einen Link einfügen oder über die Suche einen Song wählen")
    youtube_list = ("youtube.com" in link or "youtu.be" in link) and "list=" in link and "watch?v=" not in link
    if youtube_list and not body.playlist_id:  # slow (yt-dlp reads every video): the worker does it
        pid = pipeline.create_playlist(None, tgt, source_url=link, status="new")
        pipeline.wake()
        return {"playlist_id": pid, "added": None, "kind": "collection"}
    try:
        found = sources.resolve(link)
    except sources.SourceError as e:
        raise HTTPException(400, str(e))
    if found.kind == "track":
        pid = body.playlist_id or pipeline.default_playlist(tgt)
    else:
        pid = body.playlist_id or pipeline.create_playlist(found.title, tgt, source_url=link)
    added = pipeline.add_tracks(pid, found.tracks)
    return {"playlist_id": pid, "added": len(added), "kind": found.kind}


@app.post("/api/playlists")
def create_playlist(body: NewPlaylist):
    """Older clients: import a playlist link (same as /api/add with a link)."""
    return {"id": add(Add(input=body.url, target_lang=body.target_lang))["playlist_id"]}


@app.delete("/api/playlists/{playlist_id}/songs/{song_id}")
def remove_song(playlist_id: str, song_id: str):
    """Take a song out of a collection; it stays in the catalog (and its translations)."""
    _playlist(playlist_id)
    with db.tx() as c:
        c.execute("DELETE FROM playlist_songs WHERE playlist_id = ? AND song_id = ?", (playlist_id, song_id))
    return {"ok": True}


@app.delete("/api/playlists/{playlist_id}")
def delete_playlist(playlist_id: str):
    _playlist(playlist_id)
    with db.tx() as c:
        c.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
    return {"ok": True}


@app.get("/api/playlists/{playlist_id}")
def get_playlist(playlist_id: str):
    pl = _playlist(playlist_id)
    rows = _playlist_songs(playlist_id, pl["target_lang"])
    ready_ids = [r["id"] for r in rows if r["status"] == "ready"]
    progress_by_song = srs.progress_by_song(ready_ids, pl["target_lang"])
    songs = []
    for pos, s in enumerate(rows, 1):
        d = {k: s[k] for k in ("id", "title", "original_artist", "source_lang", "lyrics_source", "error", "cover", "isrc")}
        d["position"] = pos
        d["performer"] = s["artist"]
        d["status"] = pipeline.display_status(s["status"], s["tr_status"])
        d["progress"] = progress_by_song.get(s["id"]) if s["status"] == "ready" else None
        songs.append(d)
    all_ids = [s["id"] for s in songs]
    return {**dict(pl), "songs": songs, "progress": srs.progress(all_ids, pl["target_lang"])}


@app.get("/api/songs/{song_id}")
def get_song(song_id: str, tgt: str | None = None):
    """Song mit Zeilen, Wörtern, Abdeckung und Fortschritt. Feste Zahl von Abfragen, egal wie lang der Text ist
    (früher 2 pro Zeile + 1 pro Zeile für die Abdeckung)."""
    s = _song(song_id)
    conn = db.connect()
    # Sammlungen des Songs inkl. Übersetzungsstand je Sammlungssprache in EINER Abfrage
    pl_rows = conn.execute(
        "SELECT p.id, p.title, p.target_lang, st.status AS tr_status FROM playlist_songs ps "
        "JOIN playlists p ON p.id = ps.playlist_id "
        "LEFT JOIN song_translations st ON st.song_id = ps.song_id AND st.target_lang = p.target_lang "
        "WHERE ps.song_id = ? ORDER BY ps.added_at",
        (song_id,),
    ).fetchall()
    playlists = [{"id": r["id"], "title": r["title"], "target_lang": r["target_lang"]} for r in pl_rows]
    tgt = tgt or (playlists[0]["target_lang"] if playlists else "de")
    own = next((r for r in pl_rows if r["target_lang"] == tgt), None)
    if own is not None:
        tr_status = own["tr_status"]
    else:  # Sprache gehört zu keiner Sammlung des Songs: eigener Blick auf den Übersetzungsstand
        row = conn.execute("SELECT status FROM song_translations WHERE song_id = ? AND target_lang = ?",
                           (song_id, tgt)).fetchone()
        tr_status = row["status"] if row else None
    line_rows = conn.execute(
        "SELECT l.id, l.text, l.lang, lt.text AS translation FROM lines l "
        "LEFT JOIN line_translations lt ON lt.line_id = l.id AND lt.target_lang = ? "
        "WHERE l.song_id = ? ORDER BY l.idx",
        (tgt, song_id),
    ).fetchall()
    word_rows = conn.execute(
        """
        SELECT o.line_id, o.token_idx, o.id, o.surface, o.char_start, o.char_end, ot.meaning, cs.state
        FROM occurrences o
        LEFT JOIN occurrence_translations ot ON ot.occurrence_id = o.id AND ot.target_lang = ?
        LEFT JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE o.song_id = ? ORDER BY o.line_id, o.token_idx
        """,
        (tgt, tgt, song_id),
    ).fetchall()
    words_by_line: dict[str, list[dict]] = {}
    for w in word_rows:
        words_by_line.setdefault(w["line_id"], []).append(
            {k: w[k] for k in ("id", "surface", "char_start", "char_end", "meaning", "state")})
    lines = [{"id": l["id"], "text": l["text"], "lang": l["lang"], "translation": l["translation"],
              "words": words_by_line.get(l["id"], [])} for l in line_rows]
    song = {k: s[k] for k in s.keys() if k != "credits"}
    song["credits"] = json.loads(s["credits"] or "[]")
    song["performer"] = s["artist"]
    song["status"] = pipeline.display_status(s["status"], tr_status)
    song["playlist_id"] = playlists[0]["id"] if playlists else None
    cov = pipeline.coverage_check(s["lyrics"], line_rows, word_rows) if s["status"] == "ready" else None
    return {"song": song, "lines": lines, "coverage": cov, "progress": srs.progress([song_id], tgt),
            "target_lang": tgt, "playlists": playlists}


@app.get("/api/songs/{song_id}/words")
def song_words(song_id: str, tgt: str | None = None):
    """All words of the song in order of first appearance, grouped by meaning."""
    _song(song_id)
    tgt = _tgt(song_id, tgt)
    rows = db.connect().execute(
        """
        SELECT o.id, o.word_id, o.surface, o.char_start, o.char_end, o.line_id, o.lemma AS s_lemma, o.pos, o.morph,
               o.role, l.text AS line, l.lang, ot.meaning, ot.lemma, ot.note, ot.phrase, ot.source, cs.state
        FROM occurrences o
        JOIN lines l ON l.id = o.line_id
        LEFT JOIN occurrence_translations ot ON ot.occurrence_id = o.id AND ot.target_lang = ?
        LEFT JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE o.song_id = ? ORDER BY l.idx, o.token_idx
        """,
        (tgt, tgt, song_id),
    ).fetchall()
    groups: dict[tuple, dict] = {}
    per_word: dict[str, int] = {}
    before: dict[str, list] = {}  # line id -> preceding tokens, for the grammar note
    for r in rows:
        per_word[r["word_id"]] = per_word.get(r["word_id"], 0) + 1
        prev = before.setdefault(r["line_id"], [])
        key = (r["word_id"], r["meaning"] or "", r["lemma"] or "", r["note"] or "", r["phrase"] or "")
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "word_id": r["word_id"], "word": r["surface"], "meaning": r["meaning"], "lemma": r["lemma"],
                "note": r["note"], "phrase": r["phrase"], "source": r["source"], "state": r["state"] or 0,
                "occurrence_ids": [], "line": r["line"], "start": r["char_start"], "end": r["char_end"],
                "role": textproc.role_info(r["role"])["title"] if r["role"] else None,
                "grammar": textproc.grammar_note(r["surface"], r["lemma"] or r["s_lemma"] or "", r["pos"],
                                                 r["morph"], list(prev), r["lang"]),
            }
        prev.append((r["surface"], r["s_lemma"], r["pos"], r["morph"]))
        g["occurrence_ids"].append(r["id"])
        if r["source"] == "user":
            g["source"] = "user"
    words = list(groups.values())
    for g in words:
        g["count"] = len(g["occurrence_ids"])
        g["count_word"] = per_word[g["word_id"]]
    return {"words": words, "distinct": len(per_word), "tokens": len(rows)}


@app.get("/api/small-words")
def small_words(playlist_id: str | None = None):
    """The small words (si, che, di, …) grouped by their roles, with an example from your songs."""
    conn = db.connect()
    if playlist_id:
        pl = _playlist(playlist_id)
        song_ids = [r[0] for r in conn.execute("SELECT song_id FROM playlist_songs WHERE playlist_id = ?", (playlist_id,))]
        tgt = pl["target_lang"]
    else:
        song_ids = [r[0] for r in conn.execute("SELECT DISTINCT song_id FROM playlist_songs")]
        tgt = "de"
    if not song_ids:
        return {"words": []}
    marks = ",".join("?" * len(song_ids))
    rows = conn.execute(
        f"""
        SELECT w.form, COUNT(*) AS n, MIN(l.text) AS line, MAX(cs.state) AS state
        FROM occurrences o
        JOIN words w ON w.id = o.word_id
        JOIN lines l ON l.id = o.line_id
        LEFT JOIN cards c ON c.word_id = w.id AND c.target_lang = ?
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE o.song_id IN ({marks}) AND w.form LIKE '%#%'
        GROUP BY w.form ORDER BY w.form
        """,
        (tgt, *song_ids),
    ).fetchall()
    bases: dict[str, dict] = {}
    for r in rows:
        base, _ = textproc.role_of_form(r["form"])
        entry = bases.setdefault(base, {"word": base, "count": 0, "roles": []})
        info = textproc.role_info(r["form"])
        entry["roles"].append({**info, "count": r["n"], "example": r["line"], "state": r["state"] or 0})
        entry["count"] += r["n"]
    words = sorted(bases.values(), key=lambda b: -b["count"])
    for b in words:
        b["roles"].sort(key=lambda x: -x["count"])
    return {"words": words}


class WordCorrection(BaseModel):
    occurrence_ids: list[str]
    meaning: str
    lemma: str | None = None
    note: str | None = None
    phrase: str | None = None  # None keeps the stored expression, "" removes it
    target_lang: str | None = None


@app.put("/api/translations")
def correct_words(body: WordCorrection):
    """Correct meaning/lemma/note of one or more occurrences (e.g. all "la" = "sie" in a song)."""
    if not body.meaning.strip():
        raise HTTPException(400, "Die Bedeutung darf nicht leer sein")
    _save_corrections(body.occurrence_ids, body.meaning, body.note, body.lemma, body.phrase, body.target_lang)
    return {"ok": True}


class LineCorrection(BaseModel):
    text: str
    target_lang: str | None = None


@app.put("/api/lines/{line_id}/translation")
def correct_line(line_id: str, body: LineCorrection):
    """Correct a line translation; identical lines of the same song (chorus) follow."""
    conn = db.connect()
    line = conn.execute("SELECT * FROM lines WHERE id = ?", (line_id,)).fetchone()
    if not line:
        raise HTTPException(404, "Zeile nicht gefunden")
    tgt = _tgt(line["song_id"], body.target_lang)
    same = [r[0] for r in conn.execute("SELECT id FROM lines WHERE song_id = ? AND text = ?", (line["song_id"], line["text"]))]
    with db.tx() as c:
        for lid in same:
            c.execute(
                "INSERT INTO line_translations(line_id, target_lang, text, source, updated_at) VALUES (?, ?, ?, 'user', ?) "
                "ON CONFLICT(line_id, target_lang) DO UPDATE SET text = excluded.text, source = 'user', "
                "updated_at = excluded.updated_at",
                (lid, tgt, body.text.strip(), db.now()),
            )
    return {"ok": True, "lines": len(same)}


class Lyrics(BaseModel):
    text: str


@app.put("/api/songs/{song_id}/lyrics")
def put_lyrics(song_id: str, body: Lyrics):
    _song(song_id)
    if not textproc.clean_lyrics(body.text):
        raise HTTPException(400, "Der Text ist leer")
    pipeline.set_manual_lyrics(song_id, body.text)
    return {"ok": True}


class SongMeta(BaseModel):
    title: str
    artist: str | None = None


@app.put("/api/songs/{song_id}")
def put_song_meta(song_id: str, body: SongMeta):
    """Titel/Interpret korrigieren (gemeinsamer Katalog – gilt für alle, die den Song haben)."""
    _song(song_id)
    if not body.title.strip():
        raise HTTPException(400, "Der Titel darf nicht leer sein")
    with db.tx() as c:
        c.execute(
            "UPDATE songs SET title = ?, artist = ?, updated_at = ? WHERE id = ?",
            (body.title.strip(), (body.artist or "").strip() or None, db.now(), song_id),
        )
    return {"ok": True}


@app.post("/api/songs/{song_id}/retry")
def retry_song(song_id: str):
    """Search the lyrics again (e.g. after an error)."""
    _song(song_id)
    with db.tx() as c:
        c.execute("DELETE FROM lines WHERE song_id = ?", (song_id,))
        c.execute("UPDATE songs SET status = 'pending', error = NULL, updated_at = ? WHERE id = ?", (db.now(), song_id))
    pipeline.wake()
    return {"ok": True}


class Correction(BaseModel):
    meaning: str
    note: str | None = None
    lemma: str | None = None
    target_lang: str | None = None


@app.put("/api/occurrences/{occurrence_id}/translation")
def correct_translation(occurrence_id: str, body: Correction):
    _save_corrections([occurrence_id], body.meaning, body.note, body.lemma, None, body.target_lang)
    return {"ok": True}


def _save_corrections(
    occurrence_ids: list[str], meaning: str, note: str | None, lemma: str | None,
    phrase: str | None = None, target_lang: str | None = None,
) -> None:
    conn = db.connect()
    rows = [dict(r) for r in conn.execute(
        f"SELECT id, song_id FROM occurrences WHERE id IN ({','.join('?' * len(occurrence_ids))})",
        occurrence_ids,
    ).fetchall()] if occurrence_ids else []
    if not occurrence_ids or len(rows) != len(set(occurrence_ids)):
        raise HTTPException(404, "Wort nicht gefunden")
    for r in rows:
        r["target_lang"] = _tgt(r["song_id"], target_lang)
    with db.tx() as c:
        for r in rows:
            c.execute(
                "INSERT INTO occurrence_translations(occurrence_id, target_lang, meaning, lemma, note, source, updated_at) "
                "VALUES (?, ?, ?, ?, ?, 'user', ?) ON CONFLICT(occurrence_id, target_lang) DO UPDATE SET "
                "meaning = excluded.meaning, note = excluded.note, source = 'user', updated_at = excluded.updated_at, "
                "lemma = COALESCE(excluded.lemma, occurrence_translations.lemma)",
                (r["id"], r["target_lang"], meaning.strip(), (lemma or "").strip() or None, (note or "").strip(), db.now()),
            )
            if phrase is not None:
                c.execute(
                    "UPDATE occurrence_translations SET phrase = ? WHERE occurrence_id = ? AND target_lang = ?",
                    (phrase.strip() or None, r["id"], r["target_lang"]),
                )


# --- learning ---------------------------------------------------------------


def _scope(scope: str) -> tuple[list[str], str]:
    """'song:<id>' or 'playlist:<id>' -> (song ids, target language)."""
    kind, _, sid = scope.partition(":")
    conn = db.connect()
    if kind == "song":
        _song(sid)
        return [sid], _tgt(sid, None)
    if kind == "playlist":
        pl = _playlist(sid)
        ids = [r[0] for r in conn.execute("SELECT song_id FROM playlist_songs WHERE playlist_id = ?", (sid,))]
        return ids, pl["target_lang"]
    raise HTTPException(400, "Unbekannter Lernbereich")


@app.get("/api/study/{scope}/next")
def study_next(scope: str, avoid: str | None = None):
    """avoid: line id shown on the previous card, so the next card uses another line."""
    song_ids, tgt = _scope(scope)
    ids = srs.scope_card_ids(song_ids, tgt)          # einmal berechnen, beide Aufrufe brauchen sie
    nxt = srs.next_card(song_ids, tgt, avoid, ids=ids)
    result = {"progress": srs.progress(song_ids, tgt, ids=ids), "new_today": srs.new_done_today(),
              "new_limit": srs.new_limit_today()}
    if nxt["card_id"]:
        result["card"] = srs.card_view(nxt["card_id"], song_ids, avoid)
    else:
        result["empty"] = nxt
    return result


class Answer(BaseModel):
    card_id: str
    rating: int
    song_id: str | None = None
    duration_ms: int | None = None


@app.post("/api/study/review")
def study_review(body: Answer):
    if body.rating not in (1, 2, 3, 4):
        raise HTTPException(400, "Bewertung muss 1–4 sein")
    return srs.review(body.card_id, body.rating, body.song_id, body.duration_ms)


@app.post("/api/study/more-new")
def more_new():
    srs.add_new_today(10)
    return {"new_limit": srs.new_limit_today()}


# --- web app ----------------------------------------------------------------

app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
