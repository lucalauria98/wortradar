
from fastapi.testclient import TestClient

from songs import db, pipeline, sources, translate
from songs.api import app

client = TestClient(app)


def new_playlist(title="A", tgt="de"):
    return pipeline.create_playlist(title, tgt)


def ref(title, artist, isrc=None):
    return sources.TrackRef(title, artist, isrc=isrc, source="deezer")


def test_same_song_in_two_collections_is_one_catalog_entry(tmpdb, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    a, b = new_playlist("A"), new_playlist("B")
    s1 = pipeline.add_tracks(a, [ref("Felicità", "Al Bano & Romina Power", "USBI10000114")])
    s2 = pipeline.add_tracks(b, [ref("Felicita'", "Al Bano & Romina Power")])  # other spelling, no ISRC
    assert s1 == s2
    assert db.connect().execute("SELECT COUNT(*) FROM songs").fetchone()[0] == 1


def test_translated_once_for_every_collection(tmpdb, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    calls = []
    monkeypatch.setattr(translate, "translate_lines", lambda lyrics, distinct, *a, **kw: calls.append(1) or ["x"] * len(distinct))
    monkeypatch.setattr(translate, "translate_words", lambda items, tgt: [[f"m:{t}" for t in it["tokens"]] for it in items])
    a, b = new_playlist("A"), new_playlist("B")
    [sid] = pipeline.add_tracks(a, [ref("Ciao", "X", "ISRC1")])
    with db.tx() as c:
        c.execute("UPDATE songs SET lyrics = 'ciao amore', status = 'lyrics' WHERE id = ?", (sid,))
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    pipeline.add_tracks(b, [ref("Ciao", "X", "ISRC1")])  # second collection, same language
    pipeline.translate_song(sid)
    assert len(calls) == 1
    got = client.get(f"/api/playlists/{b}").json()["songs"][0]
    assert got["status"] == "ready"


def test_other_target_language_is_a_new_translation_job(tmpdb, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    [sid] = pipeline.add_tracks(new_playlist("A", "de"), [ref("Ciao", "X")])
    pipeline.add_tracks(new_playlist("B", "en"), [ref("Ciao", "X")])
    langs = {r[0] for r in db.connect().execute("SELECT target_lang FROM song_translations WHERE song_id = ?", (sid,))}
    assert langs == {"de", "en"}


def test_duplicate_found_by_isrc_is_merged(tmpdb, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    pl = new_playlist()
    [first] = pipeline.add_tracks(pl, [ref("Gloria", "Umberto Tozzi", "ITA000")])
    [second] = pipeline.add_tracks(pl, [ref("Gloria (Remastered)", "U. Tozzi")])  # different key, no ISRC yet
    assert first != second

    def enrich(r):
        r.isrc = "ITA000"
        return r

    monkeypatch.setattr(sources, "enrich", enrich)
    pipeline.prepare_song(second)
    ids = [r[0] for r in db.connect().execute("SELECT song_id FROM playlist_songs WHERE playlist_id = ?", (pl,))]
    assert ids == [first]
    assert db.connect().execute("SELECT COUNT(*) FROM songs").fetchone()[0] == 1


def test_add_search_result_goes_to_meine_songs(tmpdb, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    r = client.post("/api/add", json={"ref": {"title": "Azzurro", "artist": "Adriano Celentano"}, "target_lang": "de"})
    assert r.status_code == 200
    pl = client.get(f"/api/playlists/{r.json()['playlist_id']}").json()
    assert pl["title"] == "Meine Songs" and pl["songs"][0]["title"] == "Azzurro"


def test_add_playlist_link_creates_collection(tmpdb, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    monkeypatch.setattr(sources, "resolve", lambda link: sources.Resolved(
        "collection", "Italo", "spotify", [ref("Gloria", "Umberto Tozzi"), ref("Azzurro", "Adriano Celentano")]))
    r = client.post("/api/add", json={"input": "https://open.spotify.com/playlist/xyz", "target_lang": "de"}).json()
    pl = client.get(f"/api/playlists/{r['playlist_id']}").json()
    assert pl["title"] == "Italo" and [s["title"] for s in pl["songs"]] == ["Gloria", "Azzurro"]


def test_removing_a_song_keeps_it_in_the_catalog(tmpdb, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    pl = new_playlist()
    [sid] = pipeline.add_tracks(pl, [ref("Gloria", "Umberto Tozzi")])
    client.delete(f"/api/playlists/{pl}/songs/{sid}")
    assert client.get(f"/api/playlists/{pl}").json()["songs"] == []
    assert db.connect().execute("SELECT COUNT(*) FROM songs").fetchone()[0] == 1
