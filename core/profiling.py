"""Messwerkzeug: zählt Datenbank-Abfragen und neue Verbindungen pro Anfrage.

Aktiv nur mit WR_PROFILE=1 (dann hängt web/main.py eine Middleware ein, die pro Anfrage eine Zeile loggt):

    [profil] GET / 312 ms · 5 Abfragen · 0 neue Verbindungen

Der Zähler ist ein *veränderliches* dict in einer ContextVar: Synchrone Endpunkte laufen in Threadpool-Threads
mit einer Kopie des Kontexts, das dict selbst ist aber dasselbe Objekt, die Zählungen kommen also beim
Aufrufer an. Ohne `begin()` (also außerhalb einer Anfrage) kosten die Zähler fast nichts.
"""
from __future__ import annotations

import contextvars
import os
import threading

ENABLED = os.environ.get("WR_PROFILE") == "1"

_counter: contextvars.ContextVar[dict | None] = contextvars.ContextVar("wr_profile", default=None)
_lock = threading.Lock()


def begin() -> dict:
    """Frischen Zähler für den aktuellen Kontext setzen und zurückgeben."""
    d = {"queries": 0, "connects": 0, "connect_ms": 0.0}
    _counter.set(d)
    return d


def current() -> dict | None:
    return _counter.get()


def count_query() -> None:
    d = _counter.get()
    if d is not None:
        with _lock:
            d["queries"] += 1


def count_connect(area: str = "", ms: float = 0.0) -> None:
    d = _counter.get()
    if d is not None:
        with _lock:
            d["connects"] += 1
            d["connect_ms"] += ms


def summary(d: dict) -> str:
    return f"{d['queries']} Abfragen · {d['connects']} neue Verbindungen"
