"""Spaced repetition with FSRS (the algorithm Anki uses).

A card is a word in a target language. It belongs to every song the word
occurs in, so learning it once counts for all of them. Studying "a song"
means: due cards of that song first, then its new cards in shuffled order.
Two cards in a row never come from the same lyric line: the answer side shows
the line translation, which would give away the neighbouring words.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from fsrs import Card, Rating, Scheduler, State

from . import db, textproc

# no fuzzing: replaying the review log always yields the same state (sync-friendly)
scheduler = Scheduler(enable_fuzzing=False)
LEARN_AHEAD = timedelta(minutes=20)
DEFAULT_NEW_PER_DAY = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> str:
    return datetime.now().astimezone().date().isoformat()


def _placeholders(ids: list[str]) -> str:
    return ",".join("?" * len(ids))


def scope_card_ids(song_ids: list[str], target_lang: str) -> list[str]:
    """Cards of the given songs, ordered by first appearance (song order, line, token)."""
    if not song_ids:
        return []
    rows = db.connect().execute(
        f"""
        SELECT c.id, MIN(s.created_at || lpad(l.idx::text, 6, '0') || lpad(o.token_idx::text, 4, '0')) AS first
        FROM occurrences o
        JOIN lines l ON l.id = o.line_id
        JOIN songs s ON s.id = o.song_id
        JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
        WHERE o.song_id IN ({_placeholders(song_ids)})
        GROUP BY c.id ORDER BY first
        """,
        (target_lang, *song_ids),
    ).fetchall()
    return [r["id"] for r in rows]


def new_limit_today() -> int:
    base = int(db.get_setting("new_per_day", str(DEFAULT_NEW_PER_DAY)))
    extra = int(db.get_setting(f"extra_new:{_today()}", "0"))
    return base + extra


def new_done_today() -> int:
    start = datetime.fromisoformat(_today()).astimezone().astimezone(timezone.utc).isoformat(timespec="seconds")
    return db.connect().execute(
        """
        SELECT COUNT(*) FROM (
            SELECT card_id, MIN(reviewed_at) AS first FROM reviews GROUP BY card_id
        ) WHERE first >= ?
        """,
        (start,),
    ).fetchone()[0]


def add_new_today(n: int = 10) -> None:
    key = f"extra_new:{_today()}"
    db.set_setting(key, str(int(db.get_setting(key, "0")) + n))


def _shuffled(key: str) -> str:
    """Stable random order for the day: reloading does not jump, tomorrow is mixed anew."""
    return hashlib.sha1(f"{_today()}|{key}".encode()).hexdigest()


def _card_lines(song_ids: list[str], target_lang: str) -> dict[str, set[str]]:
    lines: dict[str, set[str]] = {}
    for r in db.connect().execute(
        f"""
        SELECT c.id, o.line_id FROM occurrences o
        JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
        WHERE o.song_id IN ({_placeholders(song_ids)})
        """,
        (target_lang, *song_ids),
    ):
        lines.setdefault(r["id"], set()).add(r["line_id"])
    return lines


def _pick(candidates: list[str], lines: dict[str, set[str]], avoid_line: str | None) -> str | None:
    """First candidate that can be shown with a line other than the previous card's."""
    for cid in candidates:
        if not avoid_line or lines.get(cid, set()) - {avoid_line}:
            return cid
    return candidates[0] if candidates else None


def next_card(song_ids: list[str], target_lang: str, avoid_line: str | None = None,
              ids: list[str] | None = None) -> dict:
    """{"card_id": ...} or {"card_id": None, "reason": ..., "next_due": ...}.

    `ids` = scope_card_ids(song_ids, target_lang), falls der Aufrufer sie schon hat (spart eine schwere Abfrage)."""
    if ids is None:
        ids = scope_card_ids(song_ids, target_lang)
    if not ids:
        return {"card_id": None, "reason": "empty"}
    conn = db.connect()
    states = {
        r["card_id"]: r
        for r in conn.execute("SELECT * FROM card_states WHERE card_id = ANY(?)", (ids,))
    }
    lines = _card_lines(song_ids, target_lang)
    now = _now()
    due = [cid for _, cid in sorted(
        (s["due"], cid) for cid, s in states.items() if datetime.fromisoformat(s["due"]) <= now
    )]
    if due:
        return {"card_id": _pick(due, lines, avoid_line)}
    new = sorted((cid for cid in ids if cid not in states), key=_shuffled)
    if new and new_done_today() < new_limit_today():
        return {"card_id": _pick(new, lines, avoid_line)}
    soon = [cid for _, cid in sorted(
        (s["due"], cid) for cid, s in states.items()
        if s["state"] != State.Review.value and datetime.fromisoformat(s["due"]) <= now + LEARN_AHEAD
    )]
    if soon:
        return {"card_id": _pick(soon, lines, avoid_line)}
    upcoming = min((s["due"] for s in states.values()), default=None)
    return {
        "card_id": None,
        "reason": "limit" if new else "done",
        "new_left": len(new),
        "next_due": upcoming,
    }


def _load(card_id: str) -> Card:
    row = db.connect().execute("SELECT fsrs FROM card_states WHERE card_id = ?", (card_id,)).fetchone()
    return Card.from_dict(json.loads(row["fsrs"])) if row else Card()


def preview(card_id: str) -> dict[int, str]:
    """Rating -> human readable next interval, for the answer buttons."""
    card = _load(card_id)
    now = _now()
    out = {}
    for rating in Rating:
        nxt, _ = scheduler.review_card(card, rating, now)
        out[rating.value] = _fmt(nxt.due - now)
    return out


def _fmt(delta: timedelta) -> str:
    s = delta.total_seconds()
    if s < 3600:
        return f"{max(1, round(s / 60))} Min"
    if s < 86400:
        return f"{round(s / 3600)} Std"
    d = s / 86400
    if d < 30:
        return f"{round(d)} T"
    if d < 365:
        return f"{d / 30:.1f} Mon".replace(".0", "")
    return f"{d / 365:.1f} J".replace(".0", "")


def review(card_id: str, rating: int, song_id: str | None = None, duration_ms: int | None = None) -> dict:
    card = _load(card_id)
    now = _now()
    card, _ = scheduler.review_card(card, Rating(rating), now)
    with db.tx() as c:
        c.execute(
            "INSERT INTO reviews(id, card_id, song_id, rating, reviewed_at, duration_ms) VALUES (?, ?, ?, ?, ?, ?)",
            (db.new_id(), card_id, song_id, rating, now.isoformat(timespec="seconds"), duration_ms),
        )
        c.execute(
            "INSERT INTO card_states(card_id, fsrs, state, due, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id, card_id) DO UPDATE SET fsrs = excluded.fsrs, state = excluded.state, "
            "due = excluded.due, updated_at = excluded.updated_at",
            (card_id, json.dumps(card.to_dict()), card.state.value, card.due.isoformat(), db.now()),
        )
    return {"state": card.state.value, "due": card.due.isoformat()}


def progress_many(playlist_ids: list[str]) -> dict[str, dict]:
    """Same numbers as `progress()`, but for every playlist in ONE pair of queries
    instead of looping (avoids N+1 roundtrips on the overview page)."""
    empty = {"cards": 0, "new": 0, "learning": 0, "known": 0, "due": 0, "tokens": 0, "understood": 0}
    if not playlist_ids:
        return {}
    out = {pid: dict(empty) for pid in playlist_ids}
    conn = db.connect()
    now = _now().isoformat()
    marks = _placeholders(playlist_ids)
    for r in conn.execute(
        f"""
        SELECT ps.playlist_id AS pid, COUNT(*) AS tokens,
               SUM(CASE WHEN cs.state = 2 THEN 1 ELSE 0 END) AS tokens_known
        FROM playlist_songs ps
        JOIN playlists p ON p.id = ps.playlist_id
        JOIN occurrences o ON o.song_id = ps.song_id
        LEFT JOIN cards c ON c.word_id = o.word_id AND c.target_lang = p.target_lang
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE ps.playlist_id IN ({marks})
        GROUP BY ps.playlist_id
        """,
        playlist_ids,
    ):
        tokens = r["tokens"] or 0
        out[r["pid"]]["tokens"] = tokens
        out[r["pid"]]["understood"] = round(100 * (r["tokens_known"] or 0) / tokens) if tokens else 0
    seen: dict[str, set[str]] = {pid: set() for pid in playlist_ids}
    for r in conn.execute(
        f"""
        SELECT DISTINCT ps.playlist_id AS pid, c.id AS card_id, cs.state, cs.due
        FROM playlist_songs ps
        JOIN playlists p ON p.id = ps.playlist_id
        JOIN occurrences o ON o.song_id = ps.song_id
        JOIN cards c ON c.word_id = o.word_id AND c.target_lang = p.target_lang
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE ps.playlist_id IN ({marks})
        """,
        playlist_ids,
    ):
        pid, cid = r["pid"], r["card_id"]
        if cid in seen[pid]:
            continue
        seen[pid].add(cid)
        c = out[pid]
        c["cards"] += 1
        if r["state"] is None:
            c["new"] += 1
        elif r["state"] == State.Review.value:
            c["known"] += 1
        else:
            c["learning"] += 1
        if r["due"] and r["due"] <= now:
            c["due"] += 1
    return out


def progress_by_song(song_ids: list[str], target_lang: str) -> dict[str, dict]:
    """Same numbers as `progress()`, but one dict per song, in one pair of queries
    instead of looping per song (avoids N+1 roundtrips on the playlist page)."""
    empty = {"cards": 0, "new": 0, "learning": 0, "known": 0, "due": 0, "tokens": 0, "understood": 0}
    if not song_ids:
        return {}
    out = {sid: dict(empty) for sid in song_ids}
    conn = db.connect()
    now = _now().isoformat()
    marks = _placeholders(song_ids)
    for r in conn.execute(
        f"""
        SELECT o.song_id AS sid, COUNT(*) AS tokens,
               SUM(CASE WHEN cs.state = 2 THEN 1 ELSE 0 END) AS tokens_known
        FROM occurrences o
        LEFT JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE o.song_id IN ({marks})
        GROUP BY o.song_id
        """,
        (target_lang, *song_ids),
    ):
        tokens = r["tokens"] or 0
        out[r["sid"]]["tokens"] = tokens
        out[r["sid"]]["understood"] = round(100 * (r["tokens_known"] or 0) / tokens) if tokens else 0
    seen: dict[str, set[str]] = {sid: set() for sid in song_ids}
    for r in conn.execute(
        f"""
        SELECT DISTINCT o.song_id AS sid, c.id AS card_id, cs.state, cs.due
        FROM occurrences o
        JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE o.song_id IN ({marks})
        """,
        (target_lang, *song_ids),
    ):
        sid, cid = r["sid"], r["card_id"]
        if cid in seen[sid]:
            continue
        seen[sid].add(cid)
        c = out[sid]
        c["cards"] += 1
        if r["state"] is None:
            c["new"] += 1
        elif r["state"] == State.Review.value:
            c["known"] += 1
        else:
            c["learning"] += 1
        if r["due"] and r["due"] <= now:
            c["due"] += 1
    return out


def progress(song_ids: list[str], target_lang: str, ids: list[str] | None = None) -> dict:
    """Counts per song scope; 'understood' = share of the lyrics' tokens whose card is in review.

    Zwei Abfragen (Token-Zählung, Kartenstände). `ids` (= scope_card_ids) ist optional: mit Karten-IDs werden
    deren Stände direkt gelesen, ohne die Karten erst über die Vorkommen zu suchen."""
    if not song_ids:
        return {}
    conn = db.connect()
    now = _now().isoformat()
    row = conn.execute(
        f"""
        SELECT COUNT(*) AS tokens,
               SUM(CASE WHEN cs.state = 2 THEN 1 ELSE 0 END) AS tokens_known
        FROM occurrences o
        LEFT JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
        LEFT JOIN card_states cs ON cs.card_id = c.id
        WHERE o.song_id IN ({_placeholders(song_ids)})
        """,
        (target_lang, *song_ids),
    ).fetchone()
    if ids is not None:
        states = conn.execute("SELECT state, due FROM card_states WHERE card_id = ANY(?)", (ids,)).fetchall() if ids else []
        n_cards = len(ids)
    else:  # Karten und ihre Stände in einem Zug (card_states ist per RLS auf den Nutzer gefiltert)
        cards = conn.execute(
            f"""
            SELECT DISTINCT c.id, cs.state, cs.due
            FROM occurrences o
            JOIN cards c ON c.word_id = o.word_id AND c.target_lang = ?
            LEFT JOIN card_states cs ON cs.card_id = c.id
            WHERE o.song_id IN ({_placeholders(song_ids)})
            """,
            (target_lang, *song_ids),
        ).fetchall()
        states = [r for r in cards if r["state"] is not None]
        n_cards = len(cards)
    counts = {"cards": n_cards, "new": 0, "learning": 0, "known": 0, "due": 0}
    if n_cards:
        counts["new"] = n_cards - len(states)
        counts["known"] = sum(1 for s in states if s["state"] == State.Review.value)
        counts["learning"] = len(states) - counts["known"]
        counts["due"] = sum(1 for s in states if s["due"] <= now)
    tokens = row["tokens"] or 0
    counts["tokens"] = tokens
    counts["understood"] = round(100 * (row["tokens_known"] or 0) / tokens) if tokens else 0
    return counts


def role_view(occ, tgt: str, lang: str) -> dict | None:
    """Role of a small word in its line, explained with the word it belongs to (e.g. the verb)."""
    if not occ["role"]:
        return None
    conn = db.connect()
    line = conn.execute(
        """
        SELECT o.token_idx, o.surface, o.lemma, o.head_idx, o.char_start, o.char_end, ot.meaning, ot.lemma AS t_lemma
        FROM occurrences o
        LEFT JOIN occurrence_translations ot ON ot.occurrence_id = o.id AND ot.target_lang = ?
        WHERE o.line_id = ? ORDER BY o.token_idx
        """,
        (tgt, occ["line_id"]),
    ).fetchall()
    i = occ["token_idx"]
    head = line[occ["head_idx"]] if occ["head_idx"] is not None and 0 <= occ["head_idx"] < len(line) else None
    head_lemma = (head["t_lemma"] or head["lemma"] or "").lower() if head else ""
    verb = head_lemma[:-1] + "si" if occ["role"] == "si#refl" and head_lemma.endswith("re") else head_lemma
    fixed = None
    if occ["role"].endswith("#fest"):  # the expression: the neighbour it is glued to
        span = [j for j in (i - 1, i + 1) if 0 <= j < len(line)
                and (occ["head_idx"] == j or line[j]["head_idx"] == i)] or [i]
        a, b = min(span + [i]), max(span + [i])
        fixed = occ["line"][line[a]["char_start"]:line[b]["char_end"]]
    return textproc.role_info(occ["role"], verb=verb or None, head=head["surface"] if head else None,
                              head_meaning=head["meaning"] if head else None, fixed=fixed)


def card_view(card_id: str, song_ids: list[str], avoid_line: str | None = None) -> dict:
    """Everything the study screen needs for one card, with context from the studied songs.

    If the word occurs in several lines, the shown line varies (per day) and is never
    the previous card's line.
    """
    conn = db.connect()
    card = conn.execute(
        "SELECT c.*, w.form, w.lang FROM cards c JOIN words w ON w.id = c.word_id WHERE c.id = ?", (card_id,)
    ).fetchone()
    tgt = card["target_lang"]
    occs = conn.execute(
        """
        SELECT o.*, l.text AS line, l.idx AS line_idx, s.title AS song_title, s.id AS sid,
               ot.meaning, ot.lemma AS t_lemma, ot.note, ot.phrase, lt.text AS line_translation
        FROM occurrences o
        JOIN lines l ON l.id = o.line_id
        JOIN songs s ON s.id = o.song_id
        LEFT JOIN occurrence_translations ot ON ot.occurrence_id = o.id AND ot.target_lang = ?
        LEFT JOIN line_translations lt ON lt.line_id = l.id AND lt.target_lang = ?
        WHERE o.word_id = ?
        ORDER BY s.created_at, l.idx, o.token_idx
        """,
        (tgt, tgt, card["word_id"]),
    ).fetchall()
    in_scope = [o for o in occs if o["sid"] in song_ids] or list(occs)
    options = [o for o in in_scope if o["line_id"] != avoid_line] or in_scope
    ctx = min(options, key=lambda o: _shuffled(f"{card_id}|{o['line_id']}"))
    others, seen = [], {(ctx["meaning"] or "").lower()}
    for o in occs:
        key = (o["meaning"] or "").lower()
        if o["meaning"] and key not in seen:
            seen.add(key)
            others.append({"meaning": o["meaning"], "line": o["line"], "song": o["song_title"],
                           "start": o["char_start"], "end": o["char_end"]})
    songs = list(dict.fromkeys(o["song_title"] for o in occs))
    lemma = ctx["t_lemma"] or ctx["lemma"]
    before = conn.execute(
        "SELECT surface, lemma, pos, morph FROM occurrences WHERE line_id = ? AND token_idx < ? ORDER BY token_idx",
        (ctx["line_id"], ctx["token_idx"]),
    ).fetchall()
    grammar = textproc.grammar_note(ctx["surface"], lemma or "", ctx["pos"], ctx["morph"],
                                    [tuple(r) for r in before], card["lang"])
    base, role_key = textproc.role_of_form(card["form"])
    role = role_view(ctx, tgt, card["lang"]) if role_key else None
    if role:
        # the other roles of the same small word, where you met them
        role["others"] = [
            {**textproc.role_info(r["form"]), "line": r["line"], "start": r["char_start"], "end": r["char_end"],
             "song": r["title"]}
            for r in conn.execute(
                """
                SELECT DISTINCT ON (w.form) w.form, l.text AS line, o.char_start, o.char_end, s.title FROM words w
                JOIN occurrences o ON o.word_id = w.id JOIN lines l ON l.id = o.line_id JOIN songs s ON s.id = o.song_id
                WHERE w.lang = ? AND w.form LIKE ? AND w.form != ? ORDER BY w.form, l.idx
                """,
                (card["lang"], base + "#%", card["form"]),
            )
        ]
        others = []  # the roles replace the list of loose "other meanings"
    return {
        "card_id": card_id,
        "word": ctx["surface"],
        "lang": card["lang"],
        "song": ctx["song_title"],
        "song_id": ctx["sid"],
        "line": ctx["line"],
        "line_id": ctx["line_id"],
        "start": ctx["char_start"],
        "end": ctx["char_end"],
        "occurrence_id": ctx["id"],
        "meaning": ctx["meaning"],
        "lemma": lemma,
        "pos": ctx["pos"],
        "note": ctx["note"],
        "phrase": ctx["phrase"],
        "grammar": grammar,
        "role": role,
        "line_translation": ctx["line_translation"],
        "other_meanings": others[:4],
        "songs": songs,
        "count": len(occs),
        "intervals": preview(card_id),
    }
