from fastapi.testclient import TestClient

from songs import db, pipeline, translate
from songs.api import app

from .conftest import add_song

client = TestClient(app)  # used without "with": the background worker is not started


def ready_song(playlist, monkeypatch, lyrics):
    monkeypatch.setattr(translate, "translate_lines", lambda lyrics, distinct, *a, **kw: ["x"] * len(distinct))
    monkeypatch.setattr(translate, "translate_words", lambda items, tgt: [[f"m:{t}" for t in it["tokens"]] for it in items])
    sid = add_song(playlist, 1, "A", lyrics)
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    return sid


def test_word_list_groups_occurrences(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, "la vedo\nla vedo\namore")
    d = client.get(f"/api/songs/{sid}/words").json()
    assert d["distinct"] == 3 and d["tokens"] == 5
    la = next(g for g in d["words"] if g["word"] == "la")
    assert la["count"] == 2 and la["count_word"] == 2


def test_correcting_a_word_updates_all_its_occurrences(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, "la vedo\nla vedo")
    la = next(g for g in client.get(f"/api/songs/{sid}/words").json()["words"] if g["word"] == "la")
    r = client.put("/api/translations", json={"occurrence_ids": la["occurrence_ids"], "meaning": "sie", "lemma": "lo", "note": ""})
    assert r.status_code == 200
    la = next(g for g in client.get(f"/api/songs/{sid}/words").json()["words"] if g["word"] == "la")
    assert (la["meaning"], la["lemma"], la["source"], la["count"]) == ("sie", "lo", "user", 2)


def test_correcting_a_line_updates_repeated_lines(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, "Tornerò\nun anno\nTornerò")
    lines = client.get(f"/api/songs/{sid}").json()["lines"]
    r = client.put(f"/api/lines/{lines[0]['id']}/translation", json={"text": "Ich werde zurückkehren"})
    assert r.json()["lines"] == 2
    lines = client.get(f"/api/songs/{sid}").json()["lines"]
    assert [l["translation"] for l in lines] == ["Ich werde zurückkehren", "x", "Ich werde zurückkehren"]


def test_empty_meaning_is_rejected(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, "ciao")
    g = client.get(f"/api/songs/{sid}/words").json()["words"][0]
    assert client.put("/api/translations", json={"occurrence_ids": g["occurrence_ids"], "meaning": " "}).status_code == 400


def test_phrase_can_be_corrected_and_removed(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, "intorno a me")
    a = next(g for g in client.get(f"/api/songs/{sid}/words").json()["words"] if g["word"] == "a")
    body = {"occurrence_ids": a["occurrence_ids"], "meaning": "um … herum", "phrase": "intorno a me = um mich herum"}
    client.put("/api/translations", json=body)
    a = next(g for g in client.get(f"/api/songs/{sid}/words").json()["words"] if g["word"] == "a")
    assert a["phrase"] == "intorno a me = um mich herum"
    client.put("/api/translations", json={**body, "phrase": ""})
    a = next(g for g in client.get(f"/api/songs/{sid}/words").json()["words"] if g["word"] == "a")
    assert a["phrase"] is None
