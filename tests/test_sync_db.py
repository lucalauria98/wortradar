"""tools/sync_db.copy_all: nur zwischen den lokalen Datenbanken wr_test und wr_test2 (nie Supabase, nie wortradar)."""
import os

import psycopg2
import pytest

from tools import sync_db
from tools.sync_db import SyncAbbruch, TABLES, copy_all, existing_tables, with_db

SRC = os.environ["DATABASE_URL"]          # wr_test (die Schutzsperre in conftest garantiert: lokal + wr_test…)
DST = with_db(SRC, "wr_test2")


@pytest.fixture
def dbs():
    try:
        raw = psycopg2.connect(DST, connect_timeout=3)
        raw.close()
    except psycopg2.OperationalError:
        pytest.skip("wr_test2 nicht erreichbar (createdb wr_test2)")
    _leeren(SRC)
    _leeren(DST)
    yield SRC, DST
    _leeren(SRC)
    _leeren(DST)


def _leeren(dsn: str) -> None:
    raw = psycopg2.connect(dsn)
    raw.autocommit = True
    cur = raw.cursor()
    have = existing_tables(cur)
    if have:
        cur.execute("TRUNCATE " + ", ".join(t for t in TABLES if t in have) + " RESTART IDENTITY CASCADE")
    raw.close()


def _sql(dsn: str, text: str, params=None, fetch: bool = False):
    raw = psycopg2.connect(dsn)
    raw.autocommit = True
    try:
        cur = raw.cursor()
        cur.execute(text, params)
        return cur.fetchall() if fetch else None
    finally:
        raw.close()


def _fuellen(dsn: str, uid: str) -> None:
    """Je ein paar Zeilen in jedem Bereich, alle mit Nutzer `uid` (eigene Beispieldaten, keine Lyrics)."""
    _sql(dsn, "INSERT INTO lemmas(lemma, zipf) VALUES ('house', 5.1), ('run', 5.5)")
    _sql(dsn, "INSERT INTO dictionary(lemma, de) VALUES ('house', 'Haus')")
    _sql(dsn, "INSERT INTO documents(user_id, title, created_at) VALUES (%s, 'Mein Text', '2026-01-01')", (uid,))
    _sql(dsn, "INSERT INTO lines(doc_id, line_no, text) SELECT id, 0, 'The house' FROM documents")
    _sql(dsn, "INSERT INTO tokens(doc_id, line_no, pos, surface, lemma_id, kind) "
              "SELECT d.id, 0, 0, 'house', l.id, 'content' FROM documents d, lemmas l WHERE l.lemma = 'house'")
    _sql(dsn, "INSERT INTO knowledge(user_id, lemma_id, status) SELECT %s, id, 'known' FROM lemmas", (uid,))
    _sql(dsn, "INSERT INTO test_answers(user_id, session, word, zipf, pseudo, answer) VALUES (%s, 's', 'w', 4, 0, 1)",
         (uid,))
    _sql(dsn, "INSERT INTO meta(user_id, key, value) VALUES (%s, 'k', 'v')", (uid,))
    _sql(dsn, "INSERT INTO lexikon(user_id, lang, word) VALUES (%s, 'en', 'house')", (uid,))
    _sql(dsn, "INSERT INTO songs.songs(id, title, status, created_at, updated_at) "
              "VALUES ('s1', 'Beispiel', 'ready', '2026-01-01', '2026-01-02')")
    _sql(dsn, "INSERT INTO songs.lines(id, song_id, idx, text, lang) VALUES ('l1', 's1', 0, 'Ciao a tutti', 'it')")
    _sql(dsn, "INSERT INTO songs.words(id, lang, form, created_at) VALUES ('w1', 'it', 'ciao', '2026-01-01')")
    _sql(dsn, "INSERT INTO songs.occurrences(id, word_id, song_id, line_id, token_idx, char_start, char_end, surface) "
              "VALUES ('o1', 'w1', 's1', 'l1', 0, 0, 4, 'Ciao')")
    _sql(dsn, "INSERT INTO songs.cards(id, word_id, target_lang, created_at) VALUES ('c1', 'w1', 'de', '2026-01-01')")
    _sql(dsn, "INSERT INTO songs.playlists(id, user_id, source_url, target_lang, created_at) "
              "VALUES ('p1', %s, 'x', 'de', '2026-01-01')", (uid,))
    _sql(dsn, "INSERT INTO songs.playlist_songs(playlist_id, song_id, position, added_at) "
              "VALUES ('p1', 's1', 0, '2026-01-01')")
    _sql(dsn, "INSERT INTO songs.card_states(user_id, card_id, fsrs, state, due, updated_at) "
              "VALUES (%s, 'c1', '{}', 1, '2026-01-02', '2026-01-01')", (uid,))
    _sql(dsn, "INSERT INTO songs.reviews(id, user_id, card_id, rating, reviewed_at) VALUES ('r1', %s, 'c1', 3, '2026-01-01')",
         (uid,))
    _sql(dsn, "INSERT INTO songs.settings(user_id, key, value) VALUES (%s, 'a', 'b'), ('', 'global', 'x')", (uid,))
    _sql(dsn, "INSERT INTO songs.llm_usage(day, provider, model, requests, tokens) VALUES ('2026-01-01', 'g', 'm', 1, 2)")


def _zaehlen(dsn: str) -> dict[str, int]:
    raw = psycopg2.connect(dsn)
    try:
        cur = raw.cursor()
        have = existing_tables(cur)
        out = {}
        for t in TABLES:
            if t in have:
                cur.execute(f"SELECT count(*) FROM {t}")
                out[t] = cur.fetchone()[0]
        return out
    finally:
        raw.close()


def _user_ids(dsn: str) -> set[str]:
    ids: set[str] = set()
    for t in ("public.documents", "public.knowledge", "public.test_answers", "public.meta", "public.lexikon",
              "songs.playlists", "songs.playlist_songs", "songs.card_states", "songs.reviews", "songs.settings"):
        ids |= {r[0] for r in _sql(dsn, f"SELECT DISTINCT user_id FROM {t}", fetch=True)}
    return ids


def test_tabellenliste_ist_vollstaendig():
    raw = psycopg2.connect(SRC)
    try:
        have = existing_tables(raw.cursor())
    finally:
        raw.close()
    assert have <= set(TABLES), f"Tabellen fehlen in sync_db.TABLES: {sorted(have - set(TABLES))}"
    assert set(TABLES) - have <= sync_db.OPTIONAL


def test_hin_und_zurueck(dbs):
    src, dst = dbs
    _fuellen(src, "u1")
    vorher = _zaehlen(src)
    assert vorher["public.documents"] == 1 and vorher["songs.reviews"] == 1

    result = copy_all(src, dst, "u1", "local")
    assert all(a == b for a, b in result.values())
    assert _zaehlen(dst) == vorher
    assert _user_ids(dst) == {"local", ""}              # alles gehört jetzt „local“, globale Einstellung bleibt ''
    # der Trigger von playlist_songs und die Verknüpfungen sind heil
    assert _sql(dst, "SELECT user_id FROM songs.playlist_songs", fetch=True) == [("local",)]
    assert _sql(dst, "SELECT d.title FROM documents d JOIN tokens t ON t.doc_id = d.id", fetch=True) == [("Mein Text",)]

    _leeren(src)
    result = copy_all(dst, src, "local", "u1")
    assert all(a == b for a, b in result.values())
    assert _zaehlen(src) == vorher
    assert _user_ids(src) == {"u1", ""}


def test_sequenzen_werden_nachgezogen(dbs):
    src, dst = dbs
    _fuellen(src, "u1")
    copy_all(src, dst, "u1", "local")
    _sql(dst, "INSERT INTO documents(user_id, title, created_at) VALUES ('local', 'Neu', '2026-02-01')")   # kein Duplikat
    ids = [r[0] for r in _sql(dst, "SELECT id FROM documents ORDER BY id", fetch=True)]
    assert len(ids) == 2 and ids[0] != ids[1]
    _sql(dst, "INSERT INTO lemmas(lemma, zipf) VALUES ('neu', 3)")


def test_fremder_nutzer_in_der_quelle_bricht_ab(dbs):
    src, dst = dbs
    _fuellen(src, "u1")
    _sql(src, "INSERT INTO meta(user_id, key, value) VALUES ('fremd', 'k', 'v')")
    _sql(dst, "INSERT INTO documents(user_id, title, created_at) VALUES ('local', 'Bleibt', '2026-01-01')")
    with pytest.raises(SyncAbbruch, match="fremd"):
        copy_all(src, dst, "u1", "local")
    assert _sql(dst, "SELECT title FROM documents", fetch=True) == [("Bleibt",)]       # Ziel unverändert


def test_fremder_nutzer_im_ziel_bricht_ab(dbs):
    src, dst = dbs
    _fuellen(src, "u1")
    _sql(dst, "INSERT INTO documents(user_id, title, created_at) VALUES ('anderer', 'Fremd', '2026-01-01')")
    with pytest.raises(SyncAbbruch, match="anderer"):
        copy_all(src, dst, "u1", "local")
    assert _sql(dst, "SELECT title FROM documents", fetch=True) == [("Fremd",)]


def test_trockenlauf_schreibt_nichts(dbs):
    src, dst = dbs
    _fuellen(src, "u1")
    _sql(dst, "INSERT INTO documents(user_id, title, created_at) VALUES ('local', 'Bleibt', '2026-01-01')")
    result = copy_all(src, dst, "u1", "local", dry_run=True)
    assert result["public.documents"] == (1, 1)
    assert _sql(dst, "SELECT title FROM documents", fetch=True) == [("Bleibt",)]
    assert _zaehlen(dst)["public.lemmas"] == 0


def test_fehler_beim_kopieren_rollt_zurueck(dbs, monkeypatch):
    src, dst = dbs
    _fuellen(src, "u1")
    _sql(dst, "INSERT INTO documents(user_id, title, created_at) VALUES ('local', 'Bleibt', '2026-01-01')")
    original = sync_db._copy_table

    def kaputt(src_conn, dst_conn, dcur, table, *a, **kw):
        if table == "songs.reviews":
            raise RuntimeError("Absturz mitten im Kopieren")
        return original(src_conn, dst_conn, dcur, table, *a, **kw)

    monkeypatch.setattr(sync_db, "_copy_table", kaputt)
    with pytest.raises(RuntimeError):
        copy_all(src, dst, "u1", "local")
    assert _sql(dst, "SELECT title FROM documents", fetch=True) == [("Bleibt",)]       # TRUNCATE zurückgerollt
    assert _zaehlen(dst)["songs.songs"] == 0


def test_read_env_value():
    text = "# Kommentar\nFOO=1\nDATABASE_URL=\"postgresql://u:p@host:5432/db\"\nBAR=x"
    assert sync_db.read_env_value(text, "DATABASE_URL") == "postgresql://u:p@host:5432/db"
    assert sync_db.read_env_value(text, "NIX") is None


def test_adressen():
    assert sync_db.is_local("postgresql://localhost:5432/wortradar")
    assert sync_db.is_local("postgresql:///wortradar")
    assert not sync_db.is_local("postgresql://u:p@db.example.com:5432/postgres")
    assert sync_db.with_db("postgresql://u:p@h:5432/a", "b") == "postgresql://u:p@h:5432/b"


def test_nutzer_zeigt_besitzer_und_titel(dbs, monkeypatch, capsys):
    src, _ = dbs
    _fuellen(src, "u1")
    _sql(src, "INSERT INTO documents(user_id, title, created_at) VALUES ('local', 'Alter Text', '2026-01-01')")
    monkeypatch.setattr(sync_db, "supabase_dsn", lambda: src)
    sync_db.cmd_nutzer(None)
    out = capsys.readouterr().out
    assert "u1" in out and "local" in out and "Mein Text" in out and "Alter Text" in out
    assert "ohne Login" in out and "public.documents" in out


def _fremder_nutzer(dsn: str, uid: str) -> None:
    """Dokument samt Zeile/Token, Wissen und Meta eines zweiten Nutzers (eigene Beispieldaten)."""
    _sql(dsn, "INSERT INTO documents(user_id, title, created_at) VALUES (%s, 'Fremder Text', '2026-01-02')", (uid,))
    _sql(dsn, "INSERT INTO lines(doc_id, line_no, text) SELECT id, 0, 'A run' FROM documents WHERE user_id = %s", (uid,))
    _sql(dsn, "INSERT INTO tokens(doc_id, line_no, pos, surface, lemma_id, kind) "
              "SELECT d.id, 0, 0, 'run', l.id, 'content' FROM documents d, lemmas l "
              "WHERE d.user_id = %s AND l.lemma = 'run'", (uid,))
    _sql(dsn, "INSERT INTO knowledge(user_id, lemma_id, status) SELECT %s, id, 'unknown' FROM lemmas WHERE lemma = 'run'",
         (uid,))
    _sql(dsn, "INSERT INTO meta(user_id, key, value) VALUES (%s, 'k', 'fremd')", (uid,))


def test_nur_nutzer_holt_nur_dessen_zeilen(dbs):
    src, dst = dbs
    _fuellen(src, "u1")
    _fremder_nutzer(src, "u2")
    _sql(src, "INSERT INTO meta(user_id, key, value) VALUES ('local', 'alt', 'x')")
    with pytest.raises(SyncAbbruch):                                  # ohne nur_nutzer bleibt der Schutz
        copy_all(src, dst, "u1", "local")
    res = copy_all(src, dst, "u1", "local", nur_nutzer=True)
    assert res["public.documents"] == (1, 1) and res["public.meta"] == (1, 1)
    assert res["public.lemmas"][0] == 2                               # gemeinsame Tabellen vollständig
    assert _sql(dst, "SELECT DISTINCT user_id FROM documents", fetch=True) == [("local",)]
    assert _sql(dst, "SELECT title FROM documents", fetch=True) == [("Mein Text",)]
    assert _sql(dst, "SELECT count(*) FROM lines", fetch=True) == [(1,)]       # nur die Zeile des eigenen Dokuments
    assert _sql(dst, "SELECT count(*) FROM tokens", fetch=True) == [(1,)]
    assert _sql(dst, "SELECT key, value FROM meta", fetch=True) == [("k", "v")]
    assert _sql(dst, "SELECT DISTINCT user_id FROM knowledge", fetch=True) == [("local",)]
    # Quelle unverändert
    assert _sql(src, "SELECT count(*) FROM documents", fetch=True) == [(2,)]


def test_zurueck_bricht_ab_wenn_supabase_andere_nutzer_hat(dbs):
    src, dst = dbs
    _fuellen(src, "u1")
    _fremder_nutzer(src, "u2")
    copy_all(src, dst, "u1", "local", nur_nutzer=True)                # lokal = nur u1
    with pytest.raises(SyncAbbruch, match="Ziel"):
        copy_all(dst, src, "local", "u1")                             # würde u2 in der „Supabase“ (src) löschen
    assert _sql(src, "SELECT count(*) FROM documents", fetch=True) == [(2,)]
