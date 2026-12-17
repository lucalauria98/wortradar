"""Ollama: erreichbar? Welche Modelle sind installiert? (nur Lesen, kurze Zeitgrenze, kurz gecacht)"""
from __future__ import annotations

import os
import re
import time

import httpx

DEFAULT_URL = "http://localhost:11434"
_TTL = 10.0
_CAPS_TTL = 600.0
_cache: dict[str, tuple[float, dict]] = {}
_caps_cache: dict[tuple[str, str], tuple[float, list[str]]] = {}


def base_url(url: str | None = None) -> str:
    """Grundadresse ohne /v1/chat/completions, /v1 oder Schrägstrich am Ende."""
    u = (url or os.environ.get("OLLAMA_URL") or DEFAULT_URL).strip()
    u = re.sub(r"/(v1(/chat/completions)?|api(/.*)?)?/*$", "", u)
    return u.rstrip("/") or DEFAULT_URL


def valid_url(url: str) -> bool:
    return bool(re.fullmatch(r"https?://[^\s/$.?#][^\s]{0,300}", url or ""))


def reset_cache() -> None:
    _cache.clear()
    _caps_cache.clear()


def capabilities(name: str, url: str | None = None, timeout: float = 3.0) -> list[str]:
    """Fähigkeiten eines Modells laut `/api/show`, z. B. ["completion", "vision"]; 10 min gecacht.

    Leere Liste heißt „unbekannt“ (altes Ollama, Fehler) – dann nichts ausschließen."""
    base = base_url(url)
    hit = _caps_cache.get((base, name))
    if hit is not None and time.monotonic() - hit[0] < _CAPS_TTL:
        return hit[1]
    try:
        r = httpx.post(f"{base}/api/show", json={"model": name}, timeout=timeout)
        r.raise_for_status()
        caps = [str(c) for c in (r.json().get("capabilities") or [])]
    except Exception:  # noqa: BLE001 – unbekannt ist kein Fehler
        caps = []
    _caps_cache[(base, name)] = (time.monotonic(), caps)
    return caps


def can_chat(name: str, url: str | None = None) -> bool:
    """Kann das Modell Text erzeugen? Einbettungs- und reine OCR-Modelle können das nicht."""
    caps = capabilities(name, url)
    return "completion" in caps if caps else True       # unbekannt → nicht ausschließen


def list_models(url: str | None = None, timeout: float = 3.0) -> dict:
    """{"ok": bool, "url": Grundadresse, "models": [{"name", "size_gb", "chat"}], "error": str | None}.

    `chat` sagt, ob das Modell übersetzen kann (Einbettungsmodelle wie bge-m3 können es nicht).
    Ohne laufendes Ollama: ok=False, kein Absturz."""
    base = base_url(url)
    hit = _cache.get(base)
    if hit is not None and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    try:
        r = httpx.get(f"{base}/api/tags", timeout=timeout)
        r.raise_for_status()
        models = [{"name": m["name"], "size_gb": round((m.get("size") or 0) / 1e9, 1)}
                  for m in r.json().get("models", []) if m.get("name")]
        models.sort(key=lambda m: m["name"])
        for m in models:
            m["chat"] = can_chat(m["name"], base)
        out = {"ok": True, "url": base, "models": models, "error": None}
    except Exception as e:  # noqa: BLE001 – nicht erreichbar, falsche Antwort … alles heißt „nicht verfügbar“
        out = {"ok": False, "url": base, "models": [], "error": f"Ollama unter {base} nicht erreichbar ({type(e).__name__})"}
    _cache[base] = (time.monotonic(), out)
    return out


def chat_models(url: str | None = None) -> list[str]:
    """Namen der installierten Modelle, die übersetzen können."""
    return [m["name"] for m in list_models(url)["models"] if m.get("chat", True)]


def installed(name: str, url: str | None = None) -> bool:
    names = {m["name"] for m in list_models(url)["models"]}
    return name in names or f"{name}:latest" in names
