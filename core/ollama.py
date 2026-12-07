"""Ollama: erreichbar? Welche Modelle sind installiert? (nur Lesen, kurze Zeitgrenze, kurz gecacht)"""
from __future__ import annotations

import os
import re
import time

import httpx

DEFAULT_URL = "http://localhost:11434"
_TTL = 10.0
_cache: dict[str, tuple[float, dict]] = {}


def base_url(url: str | None = None) -> str:
    """Grundadresse ohne /v1/chat/completions, /v1 oder Schrägstrich am Ende."""
    u = (url or os.environ.get("OLLAMA_URL") or DEFAULT_URL).strip()
    u = re.sub(r"/(v1(/chat/completions)?|api(/.*)?)?/*$", "", u)
    return u.rstrip("/") or DEFAULT_URL


def valid_url(url: str) -> bool:
    return bool(re.fullmatch(r"https?://[^\s/$.?#][^\s]{0,300}", url or ""))


def reset_cache() -> None:
    _cache.clear()


def list_models(url: str | None = None, timeout: float = 3.0) -> dict:
    """{"ok": bool, "url": Grundadresse, "models": [{"name", "size_gb"}], "error": str | None}.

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
        out = {"ok": True, "url": base, "models": sorted(models, key=lambda m: m["name"]), "error": None}
    except Exception as e:  # noqa: BLE001 – nicht erreichbar, falsche Antwort … alles heißt „nicht verfügbar“
        out = {"ok": False, "url": base, "models": [], "error": f"Ollama unter {base} nicht erreichbar ({type(e).__name__})"}
    _cache[base] = (time.monotonic(), out)
    return out


def installed(name: str, url: str | None = None) -> bool:
    names = {m["name"] for m in list_models(url)["models"]}
    return name in names or f"{name}:latest" in names
