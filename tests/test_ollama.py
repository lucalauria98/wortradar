"""core/ollama.py: Adresse säubern, installierte Modelle lesen (ohne echtes Ollama)."""
import httpx
import pytest

from core import ollama


@pytest.fixture(autouse=True)
def frisch():
    ollama.reset_cache()
    yield
    ollama.reset_cache()


@pytest.mark.parametrize("url,erwartet", [
    ("http://localhost:11434", "http://localhost:11434"),
    ("http://localhost:11434/", "http://localhost:11434"),
    ("http://localhost:11434/v1", "http://localhost:11434"),
    ("http://localhost:11434/v1/chat/completions", "http://localhost:11434"),
    ("http://mini.local:11434/api/chat", "http://mini.local:11434"),
    ("", "http://localhost:11434"),
])
def test_base_url(url, erwartet, monkeypatch):
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    assert ollama.base_url(url) == erwartet


def test_valid_url():
    assert ollama.valid_url("http://localhost:11434") and ollama.valid_url("https://x.example/v1")
    for bad in ("", "localhost:11434", "ftp://x", "http://a b", "javascript:alert(1)"):
        assert not ollama.valid_url(bad)


class _Resp:
    def __init__(self, data): self._d = data
    def raise_for_status(self): pass
    def json(self): return self._d


CAPS = {"qwen3:8b": ["completion", "tools"], "llama3.2:3b": ["completion"],
        "bge-m3:latest": ["embedding"]}


def _fake_ollama(monkeypatch, models, caps=CAPS, show_ok=True):
    """Tut so, als liefe Ollama mit diesen Modellen. Gibt die Liste der aufgerufenen Adressen zurück."""
    calls: list[str] = []

    def get(url, **k):
        calls.append(url)
        return _Resp({"models": models})

    def post(url, json=None, **k):
        calls.append(f"{url}:{(json or {}).get('model')}")
        if not show_ok:
            raise httpx.ConnectError("kein /api/show")
        return _Resp({"capabilities": caps.get((json or {})["model"], [])})

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    return calls


def test_installierte_modelle(monkeypatch):
    calls = _fake_ollama(monkeypatch, [{"name": "qwen3:8b", "size": 5_200_000_000},
                                       {"name": "llama3.2:3b", "size": 2_000_000_000}])
    r = ollama.list_models("http://localhost:11434/v1/chat/completions")
    assert r["ok"] and r["error"] is None
    assert r["models"] == [{"name": "llama3.2:3b", "size_gb": 2.0, "chat": True},
                           {"name": "qwen3:8b", "size_gb": 5.2, "chat": True}]
    assert calls[0] == "http://localhost:11434/api/tags"
    ollama.list_models("http://localhost:11434")                       # gecacht
    assert calls.count("http://localhost:11434/api/tags") == 1
    assert ollama.installed("qwen3:8b") is True and ollama.installed("llama3.2") is False


def test_einbettungsmodelle_koennen_nicht_uebersetzen(monkeypatch):
    _fake_ollama(monkeypatch, [{"name": "bge-m3:latest", "size": 1_100_000_000},
                               {"name": "qwen3:8b", "size": 5_200_000_000}])
    r = ollama.list_models("http://localhost:11434")
    assert [(m["name"], m["chat"]) for m in r["models"]] == [("bge-m3:latest", False), ("qwen3:8b", True)]
    assert ollama.chat_models("http://localhost:11434") == ["qwen3:8b"]
    assert ollama.can_chat("bge-m3:latest", "http://localhost:11434") is False


def test_faehigkeiten_gecacht_und_unbekannt_bleibt_erlaubt(monkeypatch):
    calls = _fake_ollama(monkeypatch, [{"name": "qwen3:8b", "size": 1}])
    ollama.capabilities("qwen3:8b", "http://localhost:11434")
    n = len(calls)
    ollama.capabilities("qwen3:8b", "http://localhost:11434")          # gecacht, kein zweiter Aufruf
    assert len(calls) == n
    ollama.reset_cache()
    _fake_ollama(monkeypatch, [{"name": "altes-modell", "size": 1}], show_ok=False)
    r = ollama.list_models("http://localhost:11434")                   # altes Ollama ohne /api/show
    assert r["ok"] and r["models"][0]["chat"] is True                  # unbekannt → nicht ausschließen


def test_nicht_erreichbar_ist_kein_absturz(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "get", boom)
    monkeypatch.setattr(httpx, "post", boom)
    r = ollama.list_models("http://localhost:11434")
    assert r["ok"] is False and r["models"] == [] and "nicht erreichbar" in r["error"]
    assert ollama.installed("x") is False and ollama.chat_models("http://localhost:11434") == []
