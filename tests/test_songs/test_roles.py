from fastapi.testclient import TestClient

from songs import db, pipeline, srs, textproc, translate
from songs.api import app

from .conftest import add_song

client = TestClient(app)


def roles(line):
    tokens = textproc.tokenize(line, "it")
    ana = textproc.analyse(line, tokens, "it")
    return {t.surface: textproc.function_role(i, tokens, ana, "it") for i, t in enumerate(tokens)}


def test_si_reflexive_vs_impersonal():
    assert roles("La pianta che mi hai regalato si è ormai seccata")["si"] == "si#refl"
    assert roles("E corre corre si sa")["si"] == "si#man"


def test_che_c_di_la():
    assert roles("Dico che ti amo")["che"] == "che#dass"
    assert roles("La rosa che mi hai lasciato")["che"] == "che#rel"
    assert roles("Che confusione")["Che"] == "che#was"
    assert roles("Intorno a me c'è il ricordo")["c'"] == "ci#esserci"
    assert roles("Intorno a me c'è il ricordo")["a"] == "a#fest"
    assert roles("Ho voglia di cantare")["di"] == "di#inf"
    assert roles("la notte")["la"] == "la#artikel"
    assert roles("la vedo")["la"] == "la#akk"


def test_nouns_and_verbs_have_no_role():
    r = roles("La rosa si è seccata")
    assert r["rosa"] is None and r["seccata"] is None


def fake_llm(monkeypatch):
    monkeypatch.setattr(translate, "translate_lines", lambda lyrics, distinct, *a, **kw: ["x"] * len(distinct))
    monkeypatch.setattr(translate, "translate_words", lambda items, tgt: [
        [{"seccata": "vertrocknet"}.get(t, f"m:{t}") for t in it["tokens"]] for it in items])


def test_each_role_is_its_own_card(playlist, monkeypatch):
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "La rosa si è ormai seccata\nE corre corre si sa")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    forms = {r[0] for r in db.connect().execute(
        "SELECT w.form FROM cards c JOIN words w ON w.id = c.word_id")}
    assert {"si#refl", "si#man"} <= forms and "si" not in forms


def test_card_explains_the_role_with_its_verb(playlist, monkeypatch):
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "La rosa si è ormai seccata\nE corre corre si sa")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    card = db.connect().execute(
        "SELECT c.id FROM cards c JOIN words w ON w.id = c.word_id WHERE w.form = 'si#refl'").fetchone()[0]
    role = srs.card_view(card, [sid])["role"]
    assert role["title"].startswith("gehört zum Verb")
    assert "seccarsi" in role["explain"] and "vertrocknet" in role["explain"]
    assert [o["title"] for o in role["others"]] == ["unpersönlich: man"]


def test_learning_state_moves_to_the_main_role(playlist, monkeypatch):
    """A card for plain "si" you already practised becomes the card of its most frequent role."""
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "La rosa si è seccata\nlei si è persa\nE corre corre si sa")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    conn = db.connect()
    # simulate the old world: occurrences point at plain "si", which has a practised card
    with db.tx() as c:
        plain = pipeline._word_id(c, "it", "si")
        c.execute("UPDATE occurrences SET word_id = ?, role = NULL WHERE surface = 'si'", (plain,))
        c.execute("INSERT INTO cards(id, word_id, target_lang, created_at) VALUES ('old', ?, 'de', ?)", (plain, db.now()))
    srs.review("old", 3, sid)
    c_refl = conn.execute("SELECT c.id FROM cards c JOIN words w ON w.id = c.word_id WHERE w.form = 'si#refl'").fetchone()
    with db.tx() as c:  # the role card made by translate_song has no state yet
        c.execute("DELETE FROM cards WHERE id = ?", (c_refl[0],))
    line = conn.execute("SELECT line_id FROM occurrences WHERE role IS NULL LIMIT 1").fetchone()[0]
    pipeline.backfill_morph(line)
    moved = conn.execute("SELECT w.form FROM cards c JOIN words w ON w.id = c.word_id WHERE c.id = 'old'").fetchone()[0]
    assert moved == "si#refl"  # 2 of 3 occurrences are reflexive
    assert conn.execute("SELECT COUNT(*) FROM reviews WHERE card_id = 'old'").fetchone()[0] == 1


def test_small_words_overview(playlist, monkeypatch):
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "La rosa si è ormai seccata\nE corre corre si sa\nDico che ti amo")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    words = {w["word"]: w for w in client.get(f"/api/small-words?playlist_id={playlist}").json()["words"]}
    assert {r["key"] for r in words["si"]["roles"]} == {"si#refl", "si#man"}
    assert words["che"]["roles"][0]["title"] == "dass"
