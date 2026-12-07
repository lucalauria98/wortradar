"""Modellwahl für die Song-Übersetzung (songs.app_config) und die Admin-Seite."""
import pytest
from fastapi.testclient import TestClient

from core import auth
from core import db as texte_db
from songs import translate
from tests.conftest import PUBLIC_TABLES, truncate

_ECHTES_CHAT = translate._chat          # test_songs/conftest sperrt _chat; hier wird es mit gepatchtem _groq gebraucht


@pytest.fixture(autouse=True)
def groq(monkeypatch, tmpdb):
    monkeypatch.setattr(translate, "PROVIDER", "groq")
    monkeypatch.setattr(translate, "GROQ_API_KEY", "test-key")
    translate.config_reset()
    yield
    translate.config_reset()


@pytest.fixture
def client(tmpdb):
    from web.main import app

    truncate(PUBLIC_TABLES)
    texte_db.set_current_user("local")
    yield TestClient(app)
    texte_db.set_current_user(None)


# ── model_for ───────────────────────────────────────────────────────────────
def test_standard_ohne_einstellung():
    assert translate.model_for("words") == translate.default_model("words")
    assert translate.model_for("lines") == translate.default_model("lines")
    assert translate.model_for("phrases") == translate.model_for("words")


def test_ueberschreiben_und_zuruecksetzen():
    translate.set_model("words", "openai/gpt-oss-20b")
    assert translate.model_for("words") == "openai/gpt-oss-20b"
    assert translate.model_for("phrases") == "openai/gpt-oss-20b"            # Redewendungen folgen den Wörtern
    assert translate.model_for("lines") == translate.default_model("lines")
    assert "openai/gpt-oss-20b" in translate.active_models()
    translate.set_model("words", None)
    assert translate.model_for("words") == translate.default_model("words")


def test_einstellung_gilt_sofort_trotz_cache_und_ist_in_der_db():
    assert translate.model_for("lines") == translate.default_model("lines")      # füllt den Cache
    translate.set_model("lines", "x/y")
    assert translate.model_for("lines") == "x/y"
    from songs import db

    assert db.connect().execute("SELECT value FROM app_config WHERE key = 'model_lines'").fetchone()[0] == "x/y"


def test_ungueltige_namen_werden_abgelehnt():
    for bad in ("a b", "x;DROP", "ä", "a" * 101):
        with pytest.raises(ValueError):
            translate.set_model("words", bad)
    with pytest.raises(ValueError):
        translate.set_model("unbekannt", "x/y")


def test_modellwahl_gilt_je_anbieter(monkeypatch):
    translate.set_model("words", "openai/gpt-oss-20b")                       # Groq-Wahl
    monkeypatch.setattr(translate, "PROVIDER", "ollama")
    translate.set_config("provider", "ollama")
    assert translate.model_for("words") == translate._OLLAMA_MODEL            # Groq-Modellname gilt nicht für Ollama
    translate.set_model("words", "llama3.2:3b")
    assert translate.model_for("words") == "llama3.2:3b"
    translate.set_config("provider", "groq")
    assert translate.model_for("words") == "openai/gpt-oss-20b"               # Groq-Wahl blieb erhalten


def test_chat_nutzt_gewaehltes_modell(monkeypatch):
    monkeypatch.setattr(translate, "_chat", _ECHTES_CHAT)
    seen = []
    monkeypatch.setattr(translate, "_groq", lambda prompt, schema, mt, to, model=None, **k: seen.append(model) or {"lines": ["a"]})
    translate.set_model("lines", "mein/modell")
    translate._chat("Satz", translate._string_list(1), "lines")
    assert seen == ["mein/modell"]


def test_anderes_modell_anderer_cache_schluessel(monkeypatch):
    monkeypatch.setattr(translate, "_chat", _ECHTES_CHAT)
    calls = []
    monkeypatch.setattr(translate, "_groq", lambda *a, **k: calls.append(k["model"]) or {"lines": ["a"]})
    translate._chat("Satz", translate._string_list(1), "lines")
    translate._chat("Satz", translate._string_list(1), "lines")              # Treffer im Cache
    translate.set_model("lines", "mein/modell")
    translate._chat("Satz", translate._string_list(1), "lines")
    assert len(calls) == 2 and calls[1] == "mein/modell"


# ── Groq-Modellliste, Test ──────────────────────────────────────────────────
class _Resp:
    def __init__(self, data): self._d = data
    def raise_for_status(self): pass
    def json(self): return self._d


def test_groq_models_filtert_und_cached(monkeypatch):
    calls = []
    data = {"data": [{"id": "openai/gpt-oss-120b"}, {"id": "whisper-large-v3"}, {"id": "meta/llama-guard-4"},
                     {"id": "groq/compound"}, {"id": "playai-tts"}, {"id": "qwen/qwen3.8-27b"}]}
    monkeypatch.setattr(translate.httpx, "get", lambda *a, **k: calls.append(1) or _Resp(data))
    translate._models_cache.clear()
    assert translate.groq_models() == ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
    translate.groq_models()
    assert len(calls) == 1


def test_groq_models_bei_fehler_leer(monkeypatch):
    def boom(*a, **k):
        raise translate.httpx.ConnectError("offline")

    monkeypatch.setattr(translate.httpx, "get", boom)
    translate._models_cache.clear()
    assert translate.groq_models() == []


def test_benchmark_misst_dauer_und_tokens(monkeypatch):
    def fake(prompt, schema, mt, to, retries=8, model=None):
        translate._record_usage(321, model)
        return {"lines": ["1. Morgen", "2. Meer", "3. Angst"]}

    monkeypatch.setattr(translate, "_groq", fake)
    r = translate.benchmark("test/modell")
    assert r["ok"] and r["tokens"] == 321 and r["output"] == ["Morgen", "Meer", "Angst"] and r["ms"] >= 0


def test_benchmark_fehler_und_ungueltiger_name(monkeypatch):
    def fail(*a, **k):
        raise translate.LLMError("Groq 404: Modell unbekannt")

    monkeypatch.setattr(translate, "_groq", fail)
    r = translate.benchmark("test/modell")
    assert not r["ok"] and "404" in r["error"]
    assert not translate.benchmark("kein name")["ok"]


def test_429_meldet_wartezeit(monkeypatch):
    msgs = []
    monkeypatch.setattr(translate, "STATUS_HOOK", msgs.append)
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)
    answers = [type("R", (), {"status_code": 429, "text": "per minute", "headers": {"retry-after": "7"}})(),
               type("R", (), {"status_code": 200, "text": "", "headers": {}, "json": lambda self: {
                   "usage": {"total_tokens": 5}, "choices": [{"message": {"content": '{"lines": ["a"]}'}}]}})()]
    monkeypatch.setattr(translate.httpx, "post", lambda *a, **k: answers.pop(0))
    assert translate._groq("p", translate._string_list(1), 100, 10, model="m/x") == {"lines": ["a"]}
    assert msgs[0].startswith("Groq-Minutenlimit – warte 8 s") and msgs[1] is None


# ── Seite ───────────────────────────────────────────────────────────────────
def test_admin_seite_lokal_erreichbar(client):
    html = client.get("/admin").text
    assert "Anbieter für die Song-Übersetzung" in html and translate.default_model("words") in html
    assert "Datenbank:" in html and "lokal" in html


def test_modellliste_als_json(client, monkeypatch):
    monkeypatch.setattr(translate, "provider_models", lambda prov=None: ["openai/gpt-oss-120b"])
    d = client.get("/admin/modelle/liste?provider=groq").json()
    assert d["ok"] and d["models"] == [{"name": "openai/gpt-oss-120b", "size_gb": None}]


def test_modelle_speichern_ueber_die_seite(client, monkeypatch):
    r = client.post("/admin/modelle", data={"words": "a/b", "lines": "c/d"}, follow_redirects=False)
    assert r.status_code == 303
    assert (translate.model_for("words"), translate.model_for("lines")) == ("a/b", "c/d")
    assert "eigene Wahl aktiv" in client.get("/admin").text
    client.post("/admin/modelle", data={"reset": "1"})
    assert translate.model_for("words") == translate.default_model("words")


def test_ungueltiger_name_ueber_die_seite_aendert_nichts(client):
    html = client.post("/admin/modelle", data={"words": "böse name!"}).text      # folgt der Weiterleitung
    assert translate.model_for("words") == translate.default_model("words")
    assert "Ungültiger Modellname" in html


def test_test_knopf_zeigt_ergebnis(client, monkeypatch):
    monkeypatch.setattr(translate, "benchmark", lambda m: {"ok": True, "ms": 812, "tokens": 150,
                                                          "output": ["Morgen"], "error": None, "model": m})
    html = client.post("/admin/modelle/test", data={"model": "a/b"}).text
    assert "812 ms" in html and "150 Tokens" in html and "Morgen" in html


def test_nicht_admin_wird_umgeleitet(client, monkeypatch):
    monkeypatch.setattr(auth, "is_configured", lambda: True)
    monkeypatch.setenv("ADMIN_EMAILS", "chef@example.org")
    from web import admin_routes

    assert admin_routes.is_admin({"id": "1", "email": "Chef@Example.org"})
    assert not admin_routes.is_admin({"id": "2", "email": "jemand@example.org"})
    assert not admin_routes.is_admin(None)
    monkeypatch.delenv("ADMIN_EMAILS")
    assert not admin_routes.is_admin({"id": "1", "email": "chef@example.org"})


def test_admin_link_in_den_einstellungen(client):
    html = client.get("/einstellungen").text
    assert 'href="/admin"' in html and "Übersetzung im Texte-Deck" in html
