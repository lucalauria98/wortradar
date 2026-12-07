"""Gemeinsame Postgres-Schicht (Supabase) für alle Bereiche von WortRadar.

- Eine Datenbank: DATABASE_URL (Supabase: *Session*-Pooler oder Direktverbindung,
  weil Sitzungsvariablen gesetzt werden).
- Nutzertrennung per Row Level Security: Jede Verbindung meldet der Datenbank,
  für wen sie gerade arbeitet (`app.user_id`). Die Policies filtern selbst –
  bestehender SQL-Code braucht dafür keine WHERE-Klausel.
- Der Hintergrund-Worker arbeitet nutzerübergreifend (`app.worker = 1`).
- SQLite-Schreibweise wird übersetzt (`?` -> `%s`, `INSERT OR IGNORE`),
  damit der übernommene Code fast unverändert bleibt.
"""
from __future__ import annotations

import contextvars
import os
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg2
import psycopg2.extras

from . import profiling

MIGRATIONS = Path(__file__).resolve().parent.parent / "supabase" / "migrations"
APP_ROLE = "wortradar_app"

_user: contextvars.ContextVar[str] = contextvars.ContextVar("wr_user", default="")
_worker: contextvars.ContextVar[bool] = contextvars.ContextVar("wr_worker", default=False)


def dsn() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL fehlt (Supabase → Project Settings → Database → Session pooler).")
    return url


# ─── Wer arbeitet gerade? ─────────────────────────────────────────────────────
def set_user(uid: str | None) -> None:
    _user.set(uid or "")


def current_user() -> str:
    return _user.get()


@contextmanager
def as_user(uid: str):
    token = _user.set(uid)
    try:
        yield
    finally:
        _user.reset(token)


@contextmanager
def as_worker():
    token = _worker.set(True)
    try:
        yield
    finally:
        _worker.reset(token)


def mark_worker_thread() -> None:
    """Für langlebige Hintergrund-Threads: dieser Thread arbeitet immer als Worker."""
    _worker.set(True)


# ─── SQLite-Schreibweise -> Postgres ─────────────────────────────────────────
_OR_IGNORE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO", re.I)


def translate_sql(sql: str, has_params: bool) -> str:
    ignore = bool(_OR_IGNORE.match(sql))
    if ignore:
        sql = _OR_IGNORE.sub("INSERT INTO", sql, count=1)
    if has_params:
        out, quoted = [], False
        for ch in sql:
            if ch == "'":
                quoted = not quoted
                out.append(ch)
            elif ch == "%":
                out.append("%%")
            elif ch == "?" and not quoted:
                out.append("%s")
            else:
                out.append(ch)
        sql = "".join(out)
    if ignore and "ON CONFLICT" not in sql.upper():
        sql = sql.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    return sql


class Conn:
    """Dünne Hülle um eine psycopg2-Verbindung mit sqlite3-ähnlicher Bedienung.

    Zeilen sind DictRows: r["spalte"] und r[0] funktionieren beide.
    """

    def __init__(self, raw, search_path: str, role: str | None):
        self.raw = raw
        self.raw.autocommit = True
        self._depth = 0
        self._ctx: tuple | None = None
        cur = raw.cursor()
        cur.execute(f"SET search_path TO {search_path}")
        if role:
            cur.execute(f"SET ROLE {role}")

    # Kontext (Nutzer/Worker) an die Sitzung melden, nur wenn er sich ändert
    def _sync(self) -> None:
        want = (current_user(), "1" if _worker.get() else "")
        if want != self._ctx:
            cur = self.raw.cursor()
            cur.execute("SELECT set_config('app.user_id', %s, false), set_config('app.worker', %s, false)", want)
            self._ctx = want

    def execute(self, sql: str, params=()):
        self._sync()
        profiling.count_query()
        cur = self.raw.cursor(cursor_factory=psycopg2.extras.DictCursor)
        params = tuple(params) if params else ()
        cur.execute(translate_sql(sql, bool(params)), params or None)
        return cur

    def executemany(self, sql: str, seq):
        self._sync()
        profiling.count_query()
        cur = self.raw.cursor(cursor_factory=psycopg2.extras.DictCursor)
        rows = [tuple(p) for p in seq]
        if rows:
            psycopg2.extras.execute_batch(cur, translate_sql(sql, True), rows)
        return cur

    # Transaktionen (verschachtelbar; nur die äußerste zählt)
    def begin(self) -> None:
        if self._depth == 0:
            self.raw.cursor().execute("BEGIN")
        self._depth += 1

    def commit(self) -> None:
        if self._depth == 1:
            self.raw.cursor().execute("COMMIT")
        self._depth = max(0, self._depth - 1)

    def rollback(self) -> None:
        if self._depth >= 1:
            self.raw.cursor().execute("ROLLBACK")
            self._ctx = None          # set_config in der Transaktion ist mit zurückgerollt
        self._depth = 0

    def __enter__(self):
        self.begin()
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self.rollback()
        else:
            self.commit()
        return False


# ─── Eine Verbindung pro Thread und Bereich ──────────────────────────────────
_local = threading.local()


def connection(area: str = "public") -> Conn:
    """area='songs' -> Schema songs (RLS über Rolle wortradar_app); 'public' -> Texte/Lexikon."""
    conns = getattr(_local, "conns", None)
    if conns is None:
        conns = _local.conns = {}
    c = conns.get(area)
    if c is not None and c.raw.closed:
        c = None
    if c is None:
        t0 = time.perf_counter()
        raw = psycopg2.connect(dsn(), keepalives=1, keepalives_idle=30, connect_timeout=10)
        if area == "songs":
            c = Conn(raw, "songs, public", APP_ROLE)
        else:
            c = Conn(raw, "public", APP_ROLE)
        conns[area] = c
        profiling.count_connect(area, (time.perf_counter() - t0) * 1000)
    return c


def reset_connections() -> None:
    """Alle Verbindungen dieses Threads schließen (Tests, Wechsel der DATABASE_URL)."""
    for c in getattr(_local, "conns", {}).values():
        try:
            c.raw.close()
        except Exception:
            pass
    _local.conns = {}


@contextmanager
def tx(area: str = "public"):
    c = connection(area)
    c.begin()
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise


# ─── Migrationen ─────────────────────────────────────────────────────────────
def migrate(dsn_override: str | None = None) -> list[str]:
    """Führt neue SQL-Dateien aus supabase/migrations der Reihe nach aus (als Eigentümer, nicht als App-Rolle).

    Ohne Argument gegen DATABASE_URL; `dsn_override` nur für tools/sync_db.py (andere Datenbank)."""
    raw = psycopg2.connect(dsn_override or dsn())
    raw.autocommit = True
    cur = raw.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS public.schema_migrations (name TEXT PRIMARY KEY, applied_at TIMESTAMPTZ DEFAULT now())")
    cur.execute("SELECT name FROM public.schema_migrations")
    done = {r[0] for r in cur.fetchall()}
    applied = []
    for f in sorted(MIGRATIONS.glob("*.sql")):
        if f.name in done:
            continue
        cur.execute("BEGIN")
        try:
            cur.execute(f.read_text(encoding="utf-8"))
            cur.execute("INSERT INTO public.schema_migrations(name) VALUES (%s)", (f.name,))
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        applied.append(f.name)
    raw.close()
    return applied
