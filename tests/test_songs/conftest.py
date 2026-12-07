import pytest

import psycopg2

from core import pg
from songs import db, translate


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """Tests never talk to Ollama; tests that need model answers patch these themselves."""
    def blocked(*a, **kw):
        raise AssertionError("unexpected LLM call in a test")

    monkeypatch.setattr(translate, "_chat", blocked)
    monkeypatch.setattr(translate, "find_expressions", lambda lines, *a, **kw: [[] for _ in lines])


SONG_TABLES = (
    "reviews, card_states, cards, occurrence_translations, line_translations, occurrences, words, lines, "
    "song_translations, playlist_songs, song_isrcs, songs, playlists, translation_cache, llm_usage, app_config, settings"
)


@pytest.fixture(scope="session")
def _schema():
    """Migrationen einmal pro Testlauf (Test-Postgres via DATABASE_URL, siehe docs/ENTWICKLUNG.md)."""
    pg.migrate()


@pytest.fixture
def tmpdb(_schema):
    """Leere Song-Tabellen; die Tests laufen als ein Nutzer, wie früher die Einzelplatz-App."""
    raw = psycopg2.connect(pg.dsn())
    raw.autocommit = True
    raw.cursor().execute(f"TRUNCATE {', '.join('songs.' + t.strip() for t in SONG_TABLES.split(','))} CASCADE")
    raw.close()
    with pg.as_user("local"):
        yield db


@pytest.fixture
def playlist(tmpdb):
    pid = db.new_id()
    with db.tx() as c:
        c.execute(
            "INSERT INTO playlists(id, source_url, title, target_lang, status, created_at) VALUES (?, ?, ?, 'de', 'imported', ?)",
            (pid, "https://music.youtube.com/playlist?list=X", "Test", db.now()),
        )
    return pid


def add_song(playlist_id: str, position: int, title: str, lyrics: str) -> str:
    """A catalog song with lyrics, linked into the collection and queued for translation."""
    sid = db.new_id()
    with db.tx() as c:
        c.execute(
            "INSERT INTO songs(id, title, lyrics, lyrics_source, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'manual', 'lyrics', ?, ?)",
            (sid, title, lyrics, f"2026-01-01T00:00:{position:02d}+00:00", db.now()),
        )
        c.execute("INSERT INTO playlist_songs(playlist_id, song_id, position, added_at) VALUES (?, ?, ?, ?)",
                  (playlist_id, sid, position, f"2026-01-01T00:00:{position:02d}+00:00"))
        tgt = c.execute("SELECT target_lang FROM playlists WHERE id = ?", (playlist_id,)).fetchone()[0]
        c.execute("INSERT INTO song_translations(song_id, target_lang, status, updated_at) VALUES (?, ?, 'queued', ?)",
                  (sid, tgt, db.now()))
    return sid
