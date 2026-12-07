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


def test_installierte_modelle(monkeypatch):
    data = {"models": [{"name": "qwen3:8b", "size": 5_200_000_000}, {"name": "llama3.2:3b", "size": 2_000_000_000}]}
    calls = []
    monkeypatch.setattr(httpx, "get", lambda url, **k: calls.append(url) or _Resp(data))
    r = ollama.list_models("http://localhost:11434/v1/chat/completions")
    assert r["ok"] and r["error"] is None
    assert r["models"] == [{"name": "llama3.2:3b", "size_gb": 2.0}, {"name": "qwen3:8b", "size_gb": 5.2}]
    assert calls == ["http://localhost:11434/api/tags"]
    ollama.list_models("http://localhost:11434")                       # gecacht
    assert len(calls) == 1
    assert ollama.installed("qwen3:8b") is True and ollama.installed("llama3.2") is False


def test_nicht_erreichbar_ist_kein_absturz(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "get", boom)
    r = ollama.list_models("http://localhost:11434")
    assert r["ok"] is False and r["models"] == [] and "nicht erreichbar" in r["error"]
    assert ollama.installed("x") is False
