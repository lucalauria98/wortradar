"""Bibliothek zeigt Texte UND Songs (Datenhaltung bleibt getrennt)."""
import pytest
from fastapi.testclient import TestClient

from core import db as texte_db
from core import pg, profiling
from songs import db, pipeline
from songs.library import library_songs
from tests.conftest import PUBLIC_TABLES, truncate

from .conftest import add_song
from .test_roles import fake_llm


@pytest.fixture
def client(tmpdb):
    from web.main import app

    truncate(PUBLIC_TABLES)
    texte_db.set_current_user("local")
    yield TestClient(app)
    texte_db.set_current_user(None)


def _fertig(playlist, position, title, lyrics="la vedo\namore", monkeypatch=None) -> str:
    fake_llm(monkeypatch)
    sid = add_song(playlist, position, title, lyrics)
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    return sid


def test_leer(tmpdb):
    assert library_songs() == []


def test_fertiger_und_wartender_song(playlist, monkeypatch):
    fertig = _fertig(playlist, 1, "Fertig", monkeypatch=monkeypatch)
    wartet = add_song(playlist, 2, "Wartet", "ciao")           # Text da, Wörter noch nicht erfasst
    with db.tx() as c:
        c.execute("UPDATE songs SET cover = 'https://example.org/c.jpg', original_artist = 'Band A' WHERE id = ?", (fertig,))
    songs = {s["id"]: s for s in library_songs()}
    assert set(songs) == {fertig, wartet}
    f, w = songs[fertig], songs[wartet]
    assert (f["title"], f["artist"], f["cover"], f["status"], f["understood"]) == \
        ("Fertig", "Band A", "https://example.org/c.jpg", "ready", 0)
    assert w["status"] == "lyrics" and w["understood"] is None and w["status_label"] == "Text gefunden"


def test_neueste_zuerst_und_song_nur_einmal(playlist, monkeypatch):
    a = _fertig(playlist, 1, "Alt", monkeypatch=monkeypatch)
    b = _fertig(playlist, 2, "Neu", monkeypatch=monkeypatch)
    pl2 = pipeline.create_playlist("Zweite", "de")
    with db.tx() as c:                                          # derselbe Song steht noch in einer zweiten Sammlung
        c.execute("INSERT INTO playlist_songs(playlist_id, song_id, position, added_at) VALUES (?, ?, 0, ?)",
                  (pl2, a, "2026-06-01T00:00:00+00:00"))
    ids = [s["id"] for s in library_songs()]
    assert sorted(ids) == sorted([a, b]) and len(ids) == 2
    assert ids == [b, a]                                        # nach erstem Hinzufügen absteigend (Neu 00:00:02, Alt 00:00:01)


def test_nur_eigene_sammlungen(playlist, monkeypatch):
    _fertig(playlist, 1, "Meins", monkeypatch=monkeypatch)
    with pg.as_user("jemand-anderes"):
        assert library_songs() == []


def test_abfragen_unabhaengig_von_der_songzahl(playlist, monkeypatch):
    _fertig(playlist, 1, "Eins", monkeypatch=monkeypatch)
    library_songs()
    c1 = profiling.begin()
    library_songs()
    wenige = c1["queries"]
    for i in range(2, 6):
        _fertig(playlist, i, f"Song {i}", monkeypatch=monkeypatch)
    c2 = profiling.begin()
    library_songs()
    assert c2["queries"] == wenige == 3


# ── Startseite ──────────────────────────────────────────────────────────────
def test_leerzustand_mit_zwei_knoepfen(client):
    html = client.get("/").text
    assert "Noch nichts in der Bibliothek" in html
    assert 'href="/import"' in html and 'href="/songs/"' in html
    assert "📄 Texte" not in html


def test_texte_und_songs_nebeneinander(client, playlist, monkeypatch):
    texte_db.create_document("Mein Text", "text")
    sid = _fertig(playlist, 1, "Mein Song", monkeypatch=monkeypatch)
    html = client.get("/").text
    assert "📄 Texte" in html and "🎵 Songs" in html
    assert "Mein Text" in html and "Mein Song" in html
    assert f'href="/songs/#/s/{sid}"' in html
    assert "% verstanden" in html


def test_nur_songs_zeigt_hinweis_bei_texten(client, playlist, monkeypatch):
    _fertig(playlist, 1, "Nur Song", monkeypatch=monkeypatch)
    html = client.get("/").text
    assert "Noch keine Texte" in html and "Nur Song" in html


def test_bibliothek_hoechstens_6_abfragen(client, playlist, monkeypatch):
    for i in range(4):
        texte_db.create_document(f"Text {i}", "text")
    for i in range(1, 5):
        _fertig(playlist, i, f"Song {i}", monkeypatch=monkeypatch)
    n = {"q": 0}
    monkeypatch.setattr(profiling, "count_query", lambda: n.__setitem__("q", n["q"] + 1))
    client.get("/")                                              # warm (Modell/Pool im Cache)
    n["q"] = 0
    assert client.get("/").status_code == 200
    assert n["q"] <= 6, n["q"]


def test_song_lernen_ist_verlinkt(client):
    assert 'href="/songs/#/"' in client.get("/learn").text


def test_songs_oberflaeche_markiert_bibliothek():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "songs" / "static"
    assert '<a href="/" class="on">' in (root / "index.html").read_text()
    assert ".tabbar a.on" in (root / "style.css").read_text()
