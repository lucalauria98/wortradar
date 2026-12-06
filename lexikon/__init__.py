"""Mein Lexikon (ehemals personalLexikon): bekannte Wörter sammeln, ohne Duplikate.

Text einfügen → jedes Wort wird auf seine Grundform gebracht und ins Lexikon
übernommen. Englische Wörter zählen sofort als „bekannt“ für die Abdeckung im
Texte-Bereich. Export als knownWords.txt wie im alten Skript.
"""
from __future__ import annotations

from core import pg

LANGS = {"en": "Englisch", "it": "Italienisch"}


def _words_en(text: str) -> list[tuple[str, float, int]]:
    from core.nlp import analyze_lines  # noqa: PLC0415
    out = {}
    for line in analyze_lines([ln for ln in text.splitlines() if ln.strip()]):
        for t in line:
            if t.lemma and any(ch.isalpha() for ch in t.lemma):   # auch „proper“: ohne Satz rät spaCy oft Eigennamen
                out[t.lemma] = (t.lemma, t.zipf, int(t.kind == "function"))
    return list(out.values())


def _words_it(text: str) -> list[str]:
    from songs import textproc  # noqa: PLC0415
    out = []
    for line in text.splitlines():
        for t in textproc.tokenize(line, "it"):
            w = textproc.dictionary_lemma(t.surface, "it") or t.form
            w = w.strip("'")
            if w and any(ch.isalpha() for ch in w):
                out.append(w)
    return list(dict.fromkeys(out))


def add_text(text: str, lang: str, source: str = "text") -> tuple[int, int]:
    """Wörter aus einem Text übernehmen. Liefert (neu, schon_bekannt)."""
    if lang == "en":
        entries = _words_en(text)
        words = [e[0] for e in entries]
        if entries:                      # zählt auch in der Texte-Abdeckung als bekannt
            from core import db  # noqa: PLC0415
            ids = db.upsert_lemmas(entries)
            db.set_status_bulk(list(ids.values()), "known")
    elif lang == "it":
        words = _words_it(text)
    else:
        raise ValueError(f"Sprache {lang!r} wird noch nicht unterstützt")
    return add_words(words, lang, source)


def add_words(words: list[str], lang: str, source: str = "hand") -> tuple[int, int]:
    words = list(dict.fromkeys(w.strip().lower() for w in words if w.strip()))
    if not words:
        return 0, 0
    with pg.tx() as c:
        before = c.execute("SELECT count(*) FROM lexikon WHERE lang = ?", (lang,)).fetchone()[0]
        c.executemany("INSERT OR IGNORE INTO lexikon(lang, word, source) VALUES (?, ?, ?)",
                      [(lang, w, source) for w in words])
        after = c.execute("SELECT count(*) FROM lexikon WHERE lang = ?", (lang,)).fetchone()[0]
    new = after - before
    return new, len(words) - new


def words(lang: str, query: str = "", limit: int = 500) -> list[dict]:
    rows = pg.connection().execute(
        "SELECT word, source, added_at FROM lexikon WHERE lang = ? AND word LIKE ? ORDER BY word LIMIT ?",
        (lang, f"%{query.lower()}%", limit),
    ).fetchall()
    return [dict(r) for r in rows]


def counts() -> dict[str, int]:
    rows = pg.connection().execute("SELECT lang, count(*) FROM lexikon GROUP BY lang").fetchall()
    return {r[0]: r[1] for r in rows}


def remove(lang: str, word: str) -> None:
    with pg.tx() as c:
        c.execute("DELETE FROM lexikon WHERE lang = ? AND word = ?", (lang, word))


def export_txt(lang: str) -> str:
    """Wie knownWords.txt im alten personalLexikon: ein Wort pro Zeile."""
    rows = pg.connection().execute("SELECT word FROM lexikon WHERE lang = ? ORDER BY word", (lang,)).fetchall()
    return "\n".join(r[0] for r in rows) + ("\n" if rows else "")
