"""Alte lokale SQLite-Daten nach Supabase übernehmen – nichts geht verloren.

    python -m tools.import_sqlite --user <supabase-user-id> \\
        --songs ../SONGS2ANKI/data/songs2anki.db \\
        --texte data/wortradar.db

--user: deine Supabase-User-ID (Authentication → Users). Ohne Login-Betrieb: local.
Mehrfaches Ausführen ist unschädlich: vorhandene Einträge werden übersprungen.
Läuft als Datenbank-Eigentümer (umgeht RLS) und setzt user_id ausdrücklich.
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import psycopg2

from core import pg


def _cols(pgc, schema: str, table: str) -> list[str]:
    pgc.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name=%s",
                (schema, table))
    return [r[0] for r in pgc.fetchall()]


def _rows(lite, table: str) -> list[dict]:
    try:
        return [dict(r) for r in lite.execute(f"SELECT * FROM {table}")]
    except sqlite3.OperationalError:
        return []


def _insert(pgc, schema: str, table: str, rows: list[dict], conflict: str = "DO NOTHING") -> int:
    if not rows:
        return 0
    target = set(_cols(pgc, schema, table))
    cols = [c for c in rows[0] if c in target]
    sql = (f"INSERT INTO {schema}.{table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
           f"ON CONFLICT {conflict}")
    n = 0
    for r in rows:
        pgc.execute(sql, [r[c] for c in cols])
        n += pgc.rowcount
    return n


def import_songs(lite_path: Path, user: str, pgc) -> dict:
    lite = sqlite3.connect(lite_path)
    lite.row_factory = sqlite3.Row
    if "playlist_id" in {r[1] for r in lite.execute("PRAGMA table_info(songs)")}:
        raise SystemExit("Alte SONGS2ANKI-Datenbank: einmal mit der alten App öffnen (Katalog-Umbau), dann importieren.")
    out = {}
    out["playlists"] = _insert(pgc, "songs", "playlists", [{**r, "user_id": user} for r in _rows(lite, "playlists")])
    for t in ("songs", "song_isrcs", "playlist_songs", "song_translations", "lines"):
        out[t] = _insert(pgc, "songs", t, _rows(lite, t))
    # Wörter: (lang, form) ist eindeutig – existiert das Wort schon, dessen id übernehmen
    words = _rows(lite, "words")
    out["words"] = _insert(pgc, "songs", "words", words)
    wmap = {}
    for w in words:
        pgc.execute("SELECT id FROM songs.words WHERE lang=%s AND form=%s", (w["lang"], w["form"]))
        wmap[w["id"]] = pgc.fetchone()[0]
    out["occurrences"] = _insert(pgc, "songs", "occurrences",
                                 [{**r, "word_id": wmap[r["word_id"]]} for r in _rows(lite, "occurrences")])
    for t in ("line_translations", "occurrence_translations"):
        out[t] = _insert(pgc, "songs", t, _rows(lite, t))
    cards = _rows(lite, "cards")
    out["cards"] = _insert(pgc, "songs", "cards", [{**r, "word_id": wmap[r["word_id"]]} for r in cards])
    cmap = {}
    for c in cards:
        pgc.execute("SELECT id FROM songs.cards WHERE word_id=%s AND target_lang=%s",
                    (wmap[c["word_id"]], c["target_lang"]))
        cmap[c["id"]] = pgc.fetchone()[0]
    out["card_states"] = _insert(pgc, "songs", "card_states",
                                 [{**r, "card_id": cmap[r["card_id"]], "user_id": user} for r in _rows(lite, "card_states")])
    out["reviews"] = _insert(pgc, "songs", "reviews",
                             [{**r, "card_id": cmap[r["card_id"]], "user_id": user} for r in _rows(lite, "reviews")])
    out["translation_cache"] = _insert(pgc, "songs", "translation_cache", _rows(lite, "translation_cache"))
    out["settings"] = _insert(pgc, "songs", "settings", [{**r, "user_id": user} for r in _rows(lite, "settings")])
    return out


def import_texte(lite_path: Path, user: str, pgc) -> dict:
    lite = sqlite3.connect(lite_path)
    lite.row_factory = sqlite3.Row
    out = {}
    # Lemmata sind gemeinsam: per Text abgleichen, ids neu zuordnen
    lemmas = _rows(lite, "lemmas")
    for r in lemmas:
        pgc.execute("INSERT INTO public.lemmas(lemma, zipf, is_function) VALUES (%s,%s,%s) ON CONFLICT(lemma) DO NOTHING",
                    (r["lemma"], r["zipf"], r["is_function"]))
    lmap = {}
    for r in lemmas:
        pgc.execute("SELECT id FROM public.lemmas WHERE lemma=%s", (r["lemma"],))
        lmap[r["id"]] = pgc.fetchone()[0]
    out["lemmas"] = len(lemmas)
    dmap = {}
    for d in _rows(lite, "documents"):
        pgc.execute("INSERT INTO public.documents(user_id, title, doc_type, created_at) VALUES (%s,%s,%s,%s) RETURNING id",
                    (user, d["title"], d["doc_type"], d["created_at"]))
        dmap[d["id"]] = pgc.fetchone()[0]
    out["documents"] = len(dmap)
    out["lines"] = _insert(pgc, "public", "lines",
                           [{**r, "doc_id": dmap[r["doc_id"]]} for r in _rows(lite, "lines") if r["doc_id"] in dmap])
    toks = [{**r, "doc_id": dmap[r["doc_id"]], "lemma_id": lmap.get(r["lemma_id"])}
            for r in _rows(lite, "tokens") if r["doc_id"] in dmap]
    out["tokens"] = _insert(pgc, "public", "tokens", toks)
    out["knowledge"] = _insert(pgc, "public", "knowledge",
                               [{**r, "user_id": user, "lemma_id": lmap[r["lemma_id"]]}
                                for r in _rows(lite, "knowledge") if r["lemma_id"] in lmap])
    out["dictionary"] = _insert(pgc, "public", "dictionary", _rows(lite, "dictionary"))
    out["test_answers"] = _insert(pgc, "public", "test_answers",
                                  [{k: v for k, v in r.items() if k != "id"} | {"user_id": user}
                                   for r in _rows(lite, "test_answers")])
    out["meta"] = _insert(pgc, "public", "meta", [{**r, "user_id": user} for r in _rows(lite, "meta")])
    return out


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--user", required=True, help="Supabase-User-ID (ohne Login: local)")
    ap.add_argument("--songs", type=Path, help="songs2anki.db (SONGS2ANKI)")
    ap.add_argument("--texte", type=Path, help="wortradar.db (wortradar)")
    a = ap.parse_args(argv)
    pg.migrate()
    raw = psycopg2.connect(pg.dsn())
    result = {}
    try:
        with raw:                       # eine Transaktion: alles oder nichts
            cur = raw.cursor()
            if a.songs:
                result["songs"] = import_songs(a.songs, a.user, cur)
            if a.texte:
                result["texte"] = import_texte(a.texte, a.user, cur)
    finally:
        raw.close()
    for area, counts in result.items():
        print(f"{area}: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    return result


if __name__ == "__main__":
    main()
