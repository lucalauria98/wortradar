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


_READ_SQL = re.compile(r"^\s*(SELECT|WITH)\b", re.I)
_CONNECT_ERRORS = (psycopg2.OperationalError, psycopg2.InterfaceError)


def _connect_raw():
    return psycopg2.connect(dsn(), keepalives=1, keepalives_idle=30, connect_timeout=10)


class Conn:
    """Dünne Hülle um eine psycopg2-Verbindung mit sqlite3-ähnlicher Bedienung.

    Zeilen sind DictRows: r["spalte"] und r[0] funktionieren beide.
    """

    def __init__(self, raw, search_path: str, role: str | None):
        self.raw = raw
        self._search_path = search_path
        self._role = role
        self._depth = 0
        self._setup()

    def _setup(self) -> None:
        self.raw.autocommit = True
        self._ctx: tuple | None = None
        # beides in EINEM Roundtrip (Supabase liegt weit weg)
        stmt = f"SET search_path TO {self._search_path}"
        if self._role:
            stmt += f"; SET ROLE {self._role}"
        self.raw.cursor().execute(stmt)

    def _reconnect(self) -> None:
        """Verbindung neu aufbauen (Supabase trennt gelegentlich Leerlauf-Verbindungen)."""
        try:
            self.raw.close()
        except Exception:
            pass
        self.raw = _connect_raw()
        self._depth = 0
        self._setup()

    # Kontext (Nutzer/Worker) an die Sitzung melden, nur wenn er sich ändert
    def _sync(self) -> None:
        want = (current_user(), "1" if _worker.get() else "")
        if want != self._ctx:
            cur = self.raw.cursor()
            cur.execute("SELECT set_config('app.user_id', %s, false), set_config('app.worker', %s, false)", want)
            self._ctx = want

    def execute(self, sql: str, params=()):
        profiling.count_query()
        params = tuple(params) if params else ()
        query = translate_sql(sql, bool(params))
        for attempt in (0, 1):
            try:
                self._sync()
                cur = self.raw.cursor(cursor_factory=psycopg2.extras.DictCursor)
                cur.execute(query, params or None)
                return cur
            except _CONNECT_ERRORS:
                # Nur Lese-Abfragen außerhalb einer Transaktion dürfen gefahrlos wiederholt werden.
                if attempt == 0 and self._depth == 0 and _READ_SQL.match(sql):
                    self._reconnect()
                    continue
                raise

    def executemany(self, sql: str, seq, page_size: int = 500):
        """Viele Zeilen mit wenigen Roundtrips (je `page_size` Zeilen eine Netzwerk-Anfrage)."""
        self._sync()
        profiling.count_query()
        cur = self.raw.cursor(cursor_factory=psycopg2.extras.DictCursor)
        rows = [tuple(p) for p in seq]
        if rows:
            psycopg2.extras.execute_batch(cur, translate_sql(sql, True), rows, page_size=page_size)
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


# ─── Verbindungen: eine pro Thread und Bereich – aber sie überleben das Thread-Ende ──
# Der Threadpool von FastAPI/AnyIO beendet Worker-Threads nach 10 s Leerlauf. Früher ging damit die
# Verbindung verloren (neuer TLS-Handshake nach Irland, ~400 ms). Jetzt landen die Verbindungen toter Threads
# in einer Freiliste und werden vom nächsten Thread wiederverwendet.
_lock = threading.Lock()
_by_thread: dict[tuple[int, str], tuple[threading.Thread, Conn]] = {}
_free: dict[str, list[Conn]] = {}
MAX_FREE_PER_AREA = 6


def _close(c: Conn) -> None:
    try:
        c.raw.close()
    except Exception:
        pass


def _reclaim_dead_threads() -> None:
    """Verbindungen beendeter Threads einsammeln (unter _lock aufrufen)."""
    for key, (thread, c) in list(_by_thread.items()):
        if thread.is_alive():
            continue
        del _by_thread[key]
        free = _free.setdefault(key[1], [])
        if c.raw.closed or c._depth != 0 or len(free) >= MAX_FREE_PER_AREA:
            _close(c)          # mitten in einer Transaktion gestorben oder Freiliste voll
        else:
            free.append(c)


def connection(area: str = "public") -> Conn:
    """area='songs' -> Schema songs (RLS über Rolle wortradar_app); 'public' -> Texte/Lexikon."""
    me = threading.current_thread()
    key = (threading.get_ident(), area)
    with _lock:
        entry = _by_thread.get(key)
        if entry is not None and entry[0] is me and not entry[1].raw.closed:
            return entry[1]
        if entry is not None:
            # Entweder ist die Verbindung zu (dann wegwerfen) oder derselbe Thread-Bezeichner wurde nach dem
            # Ende des alten Threads neu vergeben (kommt sofort vor): dann übernehmen wir dessen Verbindung,
            # sofern sie heil und nicht mitten in einer Transaktion ist.
            del _by_thread[key]
            old = entry[1]
            if not old.raw.closed and old._depth == 0:
                _by_thread[key] = (me, old)
                return old
            _close(old)
        _reclaim_dead_threads()
        free = _free.setdefault(area, [])
        c = None
        while free and c is None:
            cand = free.pop()
            if not cand.raw.closed:
                c = cand
        if c is not None:
            _by_thread[key] = (me, c)
            return c
    # Neue Verbindung außerhalb des Locks aufbauen (dauert, blockiert sonst alle Threads)
    t0 = time.perf_counter()
    raw = _connect_raw()
    c = Conn(raw, "songs, public" if area == "songs" else "public", APP_ROLE)
    profiling.count_connect(area, (time.perf_counter() - t0) * 1000)
    with _lock:
        _by_thread[key] = (me, c)
    return c


def reset_connections() -> None:
    """ALLE Verbindungen schließen (Tests, Wechsel der DATABASE_URL)."""
    with _lock:
        for _, c in _by_thread.values():
            _close(c)
        for free in _free.values():
            for c in free:
                _close(c)
        _by_thread.clear()
        _free.clear()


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
