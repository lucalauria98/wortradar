"""Phase 2: gebündelte Abfragen und Caches im Texte-Bereich (Ergebnisse gleich, weniger Roundtrips)."""
import pytest
from fastapi.testclient import TestClient

from core import db, dictionary, profiling
from core import vocab_model as vm
from core.coverage import doc_stats, doc_stats_many
from core.importers import parse_pasted
from core.pipeline import ingest_document
from tests.conftest import PUBLIC_TABLES, truncate

TEXTE = [
    "The quick brown fox jumps over the lazy dog near the quiet riverbank.",
    "Serendipity is a delightful word that few people use in everyday conversation.",
    "The ephemeral fox was not amused by the dog. The dog barked at the fox again.",
    "Hello world. Hello again, said the dog to the fox.",
    "Quantum entanglement baffles even seasoned physicists, yet the fox remains unimpressed.",
]


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES)
    db.set_current_user("anna")
    vm.save_model({"a": 1.8, "b": 4.2, "g": 0.0})
    yield
    db.set_current_user(None)


def _docs(n: int) -> list[int]:
    return [ingest_document(f"Text {i}", "text", parse_pasted(TEXTE[i])) for i in range(n)]


def _abfragen(fn) -> int:
    counter = profiling.begin()
    fn()
    return counter["queries"]


# ── doc_stats_many == doc_stats ─────────────────────────────────────────────
def test_doc_stats_many_gleich_doc_stats():
    ids = _docs(4)
    lemmas = db.doc_lemma_summary(ids[0])
    db.set_status(lemmas[0]["lemma_id"], "known")
    db.set_status(lemmas[1]["lemma_id"], "unknown")
    db.set_status(lemmas[2]["lemma_id"], "learning")
    db.set_status(lemmas[3]["lemma_id"], "ignored")
    many = doc_stats_many(ids + [db.create_document("leer", "text")])
    assert set(many) >= set(ids)
    for i in ids:
        a, b = many[i], doc_stats(i)
        assert a.coverage == pytest.approx(b.coverage)
        for feld in ("n_tokens", "n_content_lemmas", "n_unknown", "n_learning", "n_known", "n_untested",
                     "words_to_98", "words_to_95"):
            assert getattr(a, feld) == getattr(b, feld), feld


def test_doc_stats_many_leer_und_fremde_dokumente():
    assert doc_stats_many([]) == {}
    doc = _docs(1)[0]
    db.set_current_user("ben")
    leer = doc_stats_many([doc])                    # gehört Anna: für Ben wie ein leeres Dokument
    assert leer[doc].n_tokens == 0 and leer[doc].coverage == 1.0


def test_abfragezahl_haengt_nicht_von_der_dokumentzahl_ab():
    def daten():
        rows = db.list_documents()
        doc_stats_many([d["id"] for d in rows])

    _docs(1)
    daten()                                         # warm (Modell im Cache)
    eins = _abfragen(daten)
    _docs(5)
    daten()
    fuenf = _abfragen(daten)
    assert eins == fuenf == 3                       # list_documents + Lemmata + Token-Arten


# ── Routen ──────────────────────────────────────────────────────────────────
@pytest.fixture
def client(monkeypatch):
    from web.main import app

    n = {"q": 0}
    monkeypatch.setattr(profiling, "count_query", lambda: n.__setitem__("q", n["q"] + 1))
    c = TestClient(app)
    c.n = n
    return c


def _get(client, path: str) -> int:
    client.n["q"] = 0
    r = client.get(path)
    assert r.status_code == 200, path
    return client.n["q"]


def test_bibliothek_abfragen_unabhaengig_von_dokumentzahl(client):
    _docs(1)
    _get(client, "/")                               # warm
    eins = _get(client, "/")
    _docs(5)
    fuenf = _get(client, "/")
    assert eins == fuenf <= 6


def test_einstellungen_wenige_abfragen(client):
    _get(client, "/einstellungen")                  # warm
    assert _get(client, "/einstellungen") <= 4


def test_unlocks_seite_laedt(client):
    _docs(2)
    assert _get(client, "/unlocks") > 0


def test_kalibrierung_loeschen_wirkt_sofort_trotz_cache(client):
    db.set_current_user(None)                       # ohne Login arbeiten die Routen als Nutzer „local“
    vm.save_model({"a": 1.8, "b": 4.2, "g": 0.0})
    assert vm.is_calibrated()
    r = client.post("/einstellungen/kalibrierung-loeschen", follow_redirects=False)
    assert r.status_code == 303
    assert not vm.is_calibrated()


def test_alles_loeschen_leert_modell_cache(client):
    db.set_current_user(None)
    vm.save_model({"a": 1.8, "b": 4.2, "g": 0.0})
    assert vm.is_calibrated()
    r = client.post("/einstellungen/alles-loeschen", data={"confirm": "LÖSCHEN"}, follow_redirects=False)
    assert r.status_code == 303
    assert not vm.is_calibrated()


# ── Meta ────────────────────────────────────────────────────────────────────
def test_meta_get_many():
    db.meta_set("a", "1")
    db.meta_set("b", "")
    assert _abfragen(lambda: db.meta_get_many(["a", "b", "fehlt"])) == 1
    assert db.meta_get_many(["a", "b", "fehlt"]) == {"a": "1", "b": "", "fehlt": None}
    assert db.meta_get_many([]) == {}
    db.set_current_user("ben")
    assert db.meta_get_many(["a"]) == {"a": None}   # nur eigene Werte


def test_get_ai_config_eine_abfrage(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    db.meta_set("ai_provider", "groq")
    db.meta_set("ai_key", "geheim")
    db.meta_set("ai_model", "mein-modell")
    holder = {}
    assert _abfragen(lambda: holder.update(cfg=dictionary.get_ai_config())) == 1
    assert holder["cfg"]["provider"] == "groq"
    assert holder["cfg"]["key"] == "geheim" and holder["cfg"]["model"] == "mein-modell"


# ── Modell-Cache ────────────────────────────────────────────────────────────
def test_load_model_cache_und_ttl(monkeypatch):
    vm.forget_model_cache()
    assert _abfragen(vm.load_model) == 1            # erster Aufruf liest die DB
    assert _abfragen(vm.load_model) == 0            # danach aus dem Speicher
    assert vm.load_model() == {"a": 1.8, "b": 4.2, "g": 0.0}
    jetzt = vm.time.monotonic()
    monkeypatch.setattr(vm.time, "monotonic", lambda: jetzt + vm._MODEL_TTL + 1)
    assert _abfragen(vm.load_model) == 1            # nach 60 s wieder frisch


def test_save_model_aktualisiert_cache_und_ist_pro_nutzer():
    vm.save_model({"a": 2.0, "b": 3.0, "g": 0.1})
    assert _abfragen(vm.load_model) == 0
    assert vm.load_model()["a"] == 2.0
    db.set_current_user("ben")
    assert vm.load_model() is None                  # Bens Modell, nicht Annas
    db.set_current_user("anna")
    vm.save_model(None)
    assert vm.load_model() is None and not vm.is_calibrated()
    assert db.meta_get_json("vocab_model") is None


def test_geaendertes_modell_wird_kopiert_nicht_geteilt():
    m = vm.load_model()
    m["a"] = 99.0                                   # darf den Cache nicht verändern
    assert vm.load_model()["a"] == 1.8


def test_pool_wird_nur_einmal_geladen(monkeypatch):
    db.meta_set_json("test_pool", {"6.0-7.5": [["house", 6.1]]})
    monkeypatch.setattr(vm, "_POOL", None)
    assert _abfragen(vm.get_pool) == 1
    assert _abfragen(vm.get_pool) == 0
    assert vm.get_pool() == {"6.0-7.5": [["house", 6.1]]}


def test_vocab_size_cache(monkeypatch):
    monkeypatch.setattr(vm, "_POOL", {"6.0-7.5": [["house", 6.1], ["run", 6.5]], "3.0-3.6": [["rare", 3.2]]})
    vm._prior_sum.cache_clear()
    a = vm.estimate_vocab_size()
    treffer = vm._prior_sum.cache_info().hits
    assert vm.estimate_vocab_size() == a
    assert vm._prior_sum.cache_info().hits == treffer + 1
    assert vm.estimate_vocab_size({"a": 3.0, "b": 5.0, "g": 0.0}) != a        # anderes Modell = andere Rechnung
    assert a > len(vm.FUNCTION_WORDS)


# ── Wörterbuch ──────────────────────────────────────────────────────────────
def test_dict_size_cache_und_invalidierung():
    assert db.dict_size() == 0
    assert _abfragen(db.dict_size) == 0             # gecacht
    db.dict_store({"house": "Haus", "dog": "Hund"}, "manuell")
    assert db.dict_size() == 2                      # dict_store hat den Cache geleert
