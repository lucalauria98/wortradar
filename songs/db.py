"""Speicher der Songs (ehemals SONGS2ANKI): Postgres/Supabase, Schema `songs`.

Die Verbindung kommt aus core.pg (eine pro Thread). Wer gerade arbeitet
(Nutzer oder Hintergrund-Worker), meldet core.pg der Datenbank; Row Level
Security filtert Sammlungen, Lernstand und Einstellungen pro Nutzer.
Der Katalog (Songs, Zeilen, Wörter, Übersetzungen, Karten) ist gemeinsam.
"""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from core import pg

AREA = "songs"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return str(uuid.uuid4())


def connect() -> pg.Conn:
    return pg.connection(AREA)


@contextmanager
def tx():
    with pg.tx(AREA) as c:
        yield c


def get_setting(key: str, default: str | None = None) -> str | None:
    row = connect().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with tx() as c:
        c.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
