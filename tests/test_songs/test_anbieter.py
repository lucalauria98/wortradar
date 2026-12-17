"""Anbieter der Song-Übersetzung: Groq, Ollama (lokal) oder eigener OpenAI-kompatibler Server – per Admin wählbar."""
import httpx
import pytest
from fastapi.testclient import TestClient

from core import auth, ollama
from core import db as texte_db
from songs import translate
from tests.conftest import PUBLIC_TABLES, truncate

_ECHTES_CHAT = translate._chat


@pytest.fixture(autouse=True)
def frisch(monkeypatch, tmpdb):
    monkeypatch.setattr(translate, "PROVIDER", "groq")
    monkeypatch.setattr(translate, "GROQ_API_KEY", "")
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


class _Resp:
    def __init__(self, status=200, data=None, text="", headers=None):
        self.status_code, self._d, self.text, self.headers = status, data or {}, text, headers or {}
    def json(self): return self._d
    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("x", request=None, response=None)


# ── Anbieter wählen ─────────────────────────────────────────────────────────
def test_anbieter_aus_umgebung_und_admin_wahl():
    assert translate.provider() == "groq"
    translate.set_config("provider", "ollama")
    assert translate.provider() == "ollama"
    translate.set_config("provider", None)
    assert translate.provider() == "groq"


def test_online_sind_eigene_adressen_gesperrt(monkeypatch):
    translate.set_config("provider", "eigen")
    monkeypatch.setattr(auth, "is_configured", lambda: True)
    assert translate.provider() == "groq"                       # Schutz des Servers
    monkeypatch.setenv("WORTRADAR_ALLOW_CUSTOM_AI", "1")
    assert translate.provider() == "eigen"


def test_set_config_prueft_eingaben():
    for key, bad in (("provider", "claude"), ("ollama_url", "localhost"), ("eigen_url", "ftp://x"),
                     ("groq_key", "mit leerzeichen"), ("model_words", "böse!"), ("unbekannt", "x")):
        with pytest.raises(ValueError):
            translate.set_config(key, bad)
    translate.set_config("ollama_url", "http://mini.local:11434")
    assert translate.ollama_url() == "http://mini.local:11434"
    translate.set_config("ollama_url", "")                       # leer = Standard
    assert translate.get_config("ollama_url") == ""


# ── Eigener OpenAI-kompatibler Anbieter ─────────────────────────────────────
def test_eigener_anbieter_nutzt_adresse_schluessel_und_kein_groq_limit(monkeypatch):
    translate.set_config("provider", "eigen")
    translate.set_config("eigen_url", "https://api.example/v1/chat/completions")
    translate.set_config("eigen_key", "geheim")
    translate.set_model("words", "mein-modell", "eigen")
    translate.set_model("lines", "mein-modell", "eigen")
    seen = {}

    def post(url, json=None, headers=None, timeout=None):
        seen.update(url=url, body=json, headers=headers)
        return _Resp(200, {"usage": {"total_tokens": 7}, "choices": [{"message": {"content": '{"lines": ["a"]}'}}]})

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(translate, "DAILY_TOKENS", 1)             # würde bei Groq sofort sperren
    translate._record_usage(999, "mein-modell")
    assert translate._groq("p", translate._string_list(1), 100, 10, model="mein-modell") == {"lines": ["a"]}
    assert seen["url"] == "https://api.example/v1/chat/completions"
    assert seen["headers"] == {"Authorization": "Bearer geheim"}
    assert seen["body"]["model"] == "mein-modell"
    assert "reasoning_effort" not in seen["body"] and "include_reasoning" not in seen["body"]
    assert translate.budget_exhausted() is False


def test_eigener_anbieter_ohne_adresse_oder_modell(monkeypatch):
    translate.set_config("provider", "eigen")
    with pytest.raises(translate.LLMError, match="Kein Modell"):
        translate._groq("p", {}, 10, 10, model="")
    with pytest.raises(translate.LLMError, match="Keine Adresse"):
        translate._groq("p", {}, 10, 10, model="m")
    assert translate.llm_available()[0] is False


def test_groq_nutzt_gespeicherten_schluessel_vor_der_umgebung(monkeypatch):
    monkeypatch.setattr(translate, "GROQ_API_KEY", "aus-env")
    assert translate.endpoint()[1] == "aus-env"
    translate.set_config("groq_key", "aus-admin")
    assert translate.endpoint() == (translate.GROQ_URL, "aus-admin")
    translate.set_config("groq_key", None)
    assert translate.endpoint()[1] == "aus-env"


def test_groq_ohne_schluessel_nicht_verfuegbar():
    ok, info = translate.llm_available()
    assert not ok and "Schlüssel" in info


# ── Ollama ──────────────────────────────────────────────────────────────────
def _ollama(monkeypatch, models, nur_einbettung=()):
    """Tut so, als liefe Ollama mit diesen Modellen (models=None: läuft nicht). Kein Netzwerk."""
    monkeypatch.setattr(ollama, "list_models", lambda url=None, timeout=3.0: {
        "ok": models is not None, "url": "http://localhost:11434", "error": None if models is not None else "aus",
        "models": [{"name": m, "size_gb": 1.0, "chat": m not in nur_einbettung} for m in (models or [])]})
    monkeypatch.setattr(ollama, "capabilities",
                        lambda name, url=None, timeout=3.0: ["embedding"] if name in nur_einbettung else ["completion"])


def test_ollama_status_laeuft_nicht_modell_fehlt_oder_ok(monkeypatch):
    translate.set_config("provider", "ollama")
    translate.set_model("words", "llama3.2:3b")
    translate.set_model("lines", "llama3.2:3b")
    _ollama(monkeypatch, None)
    assert translate.llm_available() == (False, "Ollama läuft nicht (ollama serve starten)")
    translate.llm_available_reset()
    _ollama(monkeypatch, ["qwen3:8b"])
    ok, info = translate.llm_available()
    assert not ok and "ollama pull llama3.2:3b" in info
    translate.llm_available_reset()
    _ollama(monkeypatch, ["llama3.2:3b"])
    assert translate.llm_available() == (True, "Ollama · llama3.2:3b")


def test_fehlendes_modell_nennt_die_installierten(monkeypatch):
    """Statt nur „Modell fehlt“ soll dastehen, was stattdessen genommen werden kann."""
    translate.set_config("provider", "ollama")
    translate.set_model("words", "qwen3:8b")
    translate.set_model("lines", "qwen3:8b")
    _ollama(monkeypatch, ["bge-m3:latest", "gemma3:12b"], nur_einbettung=["bge-m3:latest"])
    ok, info = translate.llm_available()
    assert not ok
    assert "ollama pull qwen3:8b" in info
    assert "gemma3:12b" in info                 # Vorschlag
    assert "bge-m3" not in info                 # kann nicht übersetzen → kein Vorschlag


def test_einbettungsmodell_als_uebersetzer_wird_gemeldet(monkeypatch):
    translate.set_config("provider", "ollama")
    translate.set_model("words", "bge-m3:latest")
    translate.set_model("lines", "bge-m3:latest")
    _ollama(monkeypatch, ["bge-m3:latest"], nur_einbettung=["bge-m3:latest"])
    ok, info = translate.llm_available()
    assert not ok and "kann nicht übersetzen" in info


def test_provider_models_blendet_einbettungsmodelle_aus(monkeypatch):
    translate.set_config("provider", "ollama")
    _ollama(monkeypatch, ["bge-m3:latest", "gemma3:12b"], nur_einbettung=["bge-m3:latest"])
    assert translate.provider_models() == ["gemma3:12b"]


def test_ollama_chat_benutzt_gewaehltes_modell_und_adresse(monkeypatch):
    monkeypatch.setattr(translate, "_chat", _ECHTES_CHAT)
    translate.set_config("provider", "ollama")
    translate.set_config("ollama_url", "http://mini.local:11434")
    translate.set_model("lines", "llama3.2:3b")
    seen = {}

    def post(url, json=None, timeout=None, **k):
        seen.update(url=url, model=json["model"])
        return type("R", (), {"raise_for_status": lambda s: None,
                              "json": lambda s: {"message": {"content": '{"lines": ["a"]}'}}})()

    monkeypatch.setattr(httpx, "post", post)
    assert translate._chat("Satz", translate._string_list(1), "lines") == {"lines": ["a"]}
    assert seen == {"url": "http://mini.local:11434/api/chat", "model": "llama3.2:3b"}


def test_provider_models_fuer_ollama(monkeypatch):
    translate.set_config("provider", "ollama")
    _ollama(monkeypatch, ["a:1", "b:2"])
    assert translate.provider_models() == ["a:1", "b:2"]


def test_benchmark_mit_ollama(monkeypatch):
    translate.set_config("provider", "ollama")
    monkeypatch.setattr(translate, "_ollama", lambda prompt, schema, mt, to, model=None: {"lines": ["a", "b", "c"]})
    r = translate.benchmark("llama3.2:3b")
    assert r["ok"] and r["output"] == ["a", "b", "c"]


# ── Admin-Seite ─────────────────────────────────────────────────────────────
def test_anbieter_speichern_ueber_die_seite_und_schluessel_bleibt_geheim(client):
    html = client.post("/admin/anbieter", data={
        "provider": "eigen", "eigen_url": "https://api.example/v1/chat/completions", "eigen_key": "supergeheim",
        "ollama_url": "", "groq_key": "gsk_geheim"}).text
    assert translate.provider() == "eigen"
    assert translate.get_config("eigen_key") == "supergeheim" and translate.get_config("groq_key") == "gsk_geheim"
    assert "supergeheim" not in html and "gsk_geheim" not in html
    assert "gespeichert – leer lassen zum Behalten" in html
    client.post("/admin/anbieter", data={"provider": "eigen", "eigen_url": "https://api.example/v1/chat/completions",
                                         "clear_eigen_key": "1"})
    assert translate.get_config("eigen_key") == ""
    assert translate.get_config("groq_key") == "gsk_geheim"      # leeres Feld lässt den Schlüssel unberührt


def test_ungueltige_adresse_aendert_nichts(client):
    html = client.post("/admin/anbieter", data={"provider": "ollama", "ollama_url": "kein-url"}).text
    assert "Ungültige Adresse" in html
    assert translate.provider() == "groq"


def test_online_gesperrt_ueber_die_seite(client, monkeypatch):
    monkeypatch.setattr(auth, "is_configured", lambda: True)
    monkeypatch.setattr("web.admin_routes.is_admin", lambda u: True)
    r = client.post("/admin/anbieter", data={"provider": "ollama"}, follow_redirects=False)
    assert r.status_code in (303, 307)
    translate.config_reset()
    assert translate.get_config("provider") == ""


def test_modellliste_fuer_ollama_mit_adresse(client, monkeypatch):
    seen = []
    monkeypatch.setattr(ollama, "list_models", lambda url=None, timeout=3.0: seen.append(url) or {
        "ok": True, "url": url, "error": None, "models": [{"name": "qwen3:8b", "size_gb": 5.2}]})
    d = client.get("/admin/modelle/liste", params={"provider": "ollama", "url": "http://mini.local:11434"}).json()
    assert d["ok"] and d["models"] == [{"name": "qwen3:8b", "size_gb": 5.2}] and seen == ["http://mini.local:11434"]
    bad = client.get("/admin/modelle/liste", params={"provider": "ollama", "url": "kein-url"}).json()
    assert bad["ok"] is False and bad["models"] == []


def test_modellliste_gesperrt_fuer_nicht_admin(client, monkeypatch):
    monkeypatch.setattr("web.admin_routes.is_admin", lambda u: False)
    assert client.get("/admin/modelle/liste").status_code == 403


def test_ollama_modelle_fuer_die_einstellungen(client, monkeypatch):
    monkeypatch.setattr(ollama, "list_models", lambda url=None, timeout=3.0: {
        "ok": True, "url": "http://localhost:11434", "error": None, "models": [{"name": "qwen3:8b", "size_gb": 5.2}]})
    d = client.get("/einstellungen/ollama-modelle").json()
    assert d["ok"] and d["models"][0]["name"] == "qwen3:8b"
    assert client.get("/einstellungen/ollama-modelle", params={"url": "kein-url"}).json()["error"] == "Ungültige Adresse"
    html = client.get("/einstellungen").text
    assert 'id="ai-models"' in html and "/einstellungen/ollama-modelle" in html


def test_ollama_modelle_online_gesperrt(client, monkeypatch):
    monkeypatch.setattr(auth, "is_configured", lambda: True)
    client.cookies.set("x", "y")
    monkeypatch.setattr("web.extras.login_required", lambda r: {"id": "u", "email": "a@b.c"})
    d = client.get("/einstellungen/ollama-modelle").json()
    assert d["ok"] is False and "gesperrt" in d["error"]
