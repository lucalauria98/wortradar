"""Postgres-Schicht (Supabase) für Texte, Wortschatz und Lernstand.

Immer Postgres über DATABASE_URL (siehe core/pg.py); das Schema kommt aus
supabase/migrations. user_id = Supabase-UUID, ohne Login 'local'.

Nutzertrennung: set_current_user() direkt nach dem Login aufrufen.
Alle nutzerspezifischen Tabellen filtern automatisch nach der gesetzten user_id.
"""
from __future__ import annotations

import contextvars
import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import profiling

# ─── Konfiguration ────────────────────────────────────────────────────────────
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "wortradar.db"

# Lazy: DATABASE_URL kann durch Streamlit-Secrets erst nach dem Import gesetzt
# werden; deshalb nie als Modul-Konstante cachen.
def _pg_url() -> str:
    from . import pg  # noqa: PLC0415
    return pg.dsn()

def _is_pg() -> bool:
    return True


# Thread-sicheres user_id-Handling (Streamlit: jede Session = eigener Thread)
_user_ctx: contextvars.ContextVar[str] = contextvars.ContextVar(
    "_user_ctx", default="local"
)


def set_current_user(uid: str | None) -> None:
    """Nach dem Login mit der Supabase-user-id aufrufen.
    Ohne Login (lokal): uid=None -> 'local'."""
    _user_ctx.set(uid if uid else "local")
    from . import pg  # noqa: PLC0415
    pg.set_user(uid if uid else "local")


def _uid() -> str:
    return _user_ctx.get()


# ─── Verbindungsabstraktion ───────────────────────────────────────────────────
class _Conn:
    """Einheitliche Schnittstelle ueber SQLite-Connection und psycopg2-Connection."""

    def __init__(self, raw, pg: bool) -> None:
        self._r = raw
        self._pg = pg

    def _q(self, sql: str) -> str:
        """SQLite-Platzhalter ? -> Postgres %s konvertieren."""
        return sql.replace("?", "%s") if self._pg else sql

    def execute(self, sql: str, params=()) -> "_Cur":
        profiling.count_query()
        if self._pg:
            import psycopg2.extras  # noqa: PLC0415
            cur = self._r.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(self._q(sql), params if params else None)
            return _Cur(cur, pg=True)
        return _Cur(self._r.execute(sql, params), pg=False)

    def executemany(self, sql: str, params_list) -> "_Cur":
        profiling.count_query()
        if self._pg:
            import psycopg2.extras  # noqa: PLC0415
            cur = self._r.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            psycopg2.extras.execute_batch(cur, self._q(sql), params_list)
            return _Cur(cur, pg=True)
        return _Cur(self._r.executemany(sql, params_list), pg=False)

    def init_schema(self, sql: str) -> None:
        if self._pg:
            cur = self._r.cursor()
            for stmt in sql.split(";"):
                stmt = stmt.strip()
                if stmt:
                    cur.execute(stmt)
        else:
            self._r.executescript(sql)


class _Cur:
    def __init__(self, raw, pg: bool) -> None:
        self._r = raw
        self._pg = pg

    def fetchone(self):
        row = self._r.fetchone()
        if row is None:
            return None
        return dict(row) if self._pg else row

    def fetchall(self):
        rows = self._r.fetchall()
        return [dict(r) for r in rows] if self._pg else rows

    @property
    def lastrowid(self) -> int:
        return self._r.lastrowid  # nur SQLite; Postgres nutzt RETURNING id


# Postgres-Verbindungspool: hält Verbindungen offen, statt pro Query neu zu
# verbinden. Das spart den teuren TCP+SSL-Handshake zum Supabase-Pooler
# (~100-200 ms) bei jeder einzelnen Abfrage - entscheidend für die gefühlte
# Geschwindigkeit, da Streamlit bei jedem Klick mehrere Queries absetzt.
_pg_pool = None
_pool_lock = threading.Lock()


def _get_pool():
    global _pg_pool
    if _pg_pool is None:
        with _pool_lock:
            if _pg_pool is None:
                import psycopg2.pool  # noqa: PLC0415
                _pg_pool = psycopg2.pool.ThreadedConnectionPool(
                    minconn=1, maxconn=16, dsn=_pg_url(),
                    # Idle-Verbindungen am Leben halten (Supabase trennt sonst):
                    keepalives=1, keepalives_idle=30,
                    keepalives_interval=10, keepalives_count=3,
                    connect_timeout=10,
                )
    return _pg_pool


@contextmanager
def get_conn():
    """Verbindung aus dem Pool, im AUTOCOMMIT-Modus: eine Abfrage = ein Roundtrip (früher BEGIN + Abfrage +
    COMMIT = 3). Mehrere zusammengehörige Schreibzugriffe gehören in `get_tx()`."""
    if _is_pg():
        pool = _get_pool()
        conn = pool.getconn()
        broken = False
        try:
            if not conn.autocommit:
                conn.autocommit = True
            yield _Conn(conn, pg=True)
        except Exception:
            broken = True
            try:
                conn.rollback()
            except Exception:  # noqa: BLE001 - Verbindung evtl. schon tot
                pass
            raise
        finally:
            # Defekte Verbindung schließen statt in den Pool zurückgeben,
            # damit der nächste Aufruf eine frische bekommt.
            pool.putconn(conn, close=broken)


@contextmanager
def get_tx():
    """Wie get_conn(), aber alles in EINER Transaktion (BEGIN/COMMIT). Bei einer Ausnahme wird die Verbindung
    geschlossen, der Server rollt zurück."""
    with get_conn() as c:
        c._r.cursor().execute("BEGIN")          # nicht über c.execute: zählt sonst als eigene Abfrage
        yield c
        c._r.cursor().execute("COMMIT")


# ─── Schema ───────────────────────────────────────────────────────────────────
# user_id DEFAULT 'local' erlaubt lokalen Betrieb ohne Login-Overhead.
# In Postgres wird user_id per Supabase-UUID gesetzt.

# Schema: supabase/migrations/*.sql (wird beim Start per core.pg.migrate() angewendet)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db() -> None:
    from . import pg  # noqa: PLC0415
    pg.migrate()


# ─── meta ─────────────────────────────────────────────────────────────────────
def meta_get(key: str, default=None):
    with get_conn() as c:
        row = c.execute(
            "SELECT value FROM meta WHERE user_id=? AND key=?", (_uid(), key)
        ).fetchone()
    return row["value"] if row else default


def meta_set(key: str, value) -> None:
    with get_conn() as c:
        c.execute(
            "INSERT INTO meta(user_id, key, value) VALUES(?,?,?) "
            "ON CONFLICT(user_id, key) DO UPDATE SET value=excluded.value",
            (_uid(), key, str(value)),
        )


def meta_get_many(keys: list[str]) -> dict[str, str | None]:
    """Mehrere Meta-Werte mit EINER Abfrage. Fehlende Schlüssel -> None."""
    out: dict[str, str | None] = {k: None for k in keys}
    if not keys:
        return out
    with get_conn() as c:
        rows = c.execute(
            "SELECT key, value FROM meta WHERE user_id=? AND key = ANY(?)", (_uid(), list(keys))
        ).fetchall()
    for r in rows:
        out[r["key"]] = r["value"]
    return out


def meta_get_json(key: str, default=None):
    raw = meta_get(key)
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def meta_set_json(key: str, obj) -> None:
    meta_set(key, json.dumps(obj, ensure_ascii=False))


# ─── documents ────────────────────────────────────────────────────────────────
def create_document(title: str, doc_type: str, artist: str | None = None) -> int:
    sql = "INSERT INTO documents(user_id, title, doc_type, artist, created_at) VALUES(?,?,?,?,?)"
    params = (_uid(), title, doc_type, artist or None, now_iso())
    with get_conn() as c:
        if _is_pg():
            cur = c.execute(sql + " RETURNING id", params)
            return cur.fetchone()["id"]
        cur = c.execute(sql, params)
        return cur.lastrowid


def delete_document(doc_id: int) -> None:
    """Löscht ein eigenes Dokument samt Zeilen und Tokens; fremde Dokumente bleiben unberührt."""
    with get_tx() as c:
        if c.execute("SELECT 1 FROM documents WHERE id=? AND user_id=?", (doc_id, _uid())).fetchone() is None:
            return
        c.execute("DELETE FROM tokens WHERE doc_id=?", (doc_id,))
        c.execute("DELETE FROM lines WHERE doc_id=?", (doc_id,))
        c.execute(
            "DELETE FROM documents WHERE id=? AND user_id=?", (doc_id, _uid())
        )


def update_document_meta(doc_id: int, title: str, artist: str | None) -> bool:
    """Ändert Titel und Interpret eines EIGENEN Dokuments. Leerer Titel = keine Änderung. True, wenn geändert."""
    title = (title or "").strip()
    if not title:
        return False
    with get_conn() as c:
        cur = c.execute("UPDATE documents SET title=?, artist=? WHERE id=? AND user_id=? RETURNING id",
                        (title, (artist or "").strip() or None, doc_id, _uid()))
        return cur.fetchone() is not None


def list_documents() -> list:
    with get_conn() as c:
        return c.execute(
            "SELECT * FROM documents WHERE user_id=? ORDER BY created_at DESC",
            (_uid(),),
        ).fetchall()


def get_document(doc_id: int):
    with get_conn() as c:
        return c.execute(
            "SELECT * FROM documents WHERE id=? AND user_id=?", (doc_id, _uid())
        ).fetchone()


# ─── lines ────────────────────────────────────────────────────────────────────
def insert_lines(doc_id: int, lines: list[tuple[int, str, float | None]]) -> None:
    with get_tx() as c:
        c.executemany(
            "INSERT INTO lines(doc_id, line_no, text, t_start) VALUES(?,?,?,?)",
            [(doc_id, n, t, ts) for (n, t, ts) in lines],
        )


def get_lines(doc_id: int) -> list:
    with get_conn() as c:
        return c.execute(
            "SELECT * FROM lines WHERE doc_id=? ORDER BY line_no", (doc_id,)
        ).fetchall()


# ─── lemmas / tokens ──────────────────────────────────────────────────────────
def upsert_lemmas(entries: list[tuple[str, float, int]]) -> dict[str, int]:
    """entries: (lemma, zipf, is_function). Liefert lemma -> id."""
    if not entries:
        return {}
    with get_conn() as c:
        c.executemany(
            "INSERT INTO lemmas(lemma, zipf, is_function) VALUES(?,?,?) "
            "ON CONFLICT(lemma) DO NOTHING",
            entries,
        )
        marks = ",".join("?" * len(entries))
        rows = c.execute(
            f"SELECT id, lemma FROM lemmas WHERE lemma IN ({marks})",
            [e[0] for e in entries],
        ).fetchall()
    return {r["lemma"]: r["id"] for r in rows}


def insert_tokens(rows: list[tuple]) -> None:
    """rows: (doc_id, line_no, pos, surface, c0, c1, lemma_id, kind)"""
    with get_tx() as c:
        c.executemany(
            "INSERT INTO tokens(doc_id, line_no, pos, surface, c0, c1, lemma_id, kind) "
            "VALUES(?,?,?,?,?,?,?,?)",
            rows,
        )


def doc_token_rows(doc_id: int) -> list:
    with get_conn() as c:
        return c.execute(
            """SELECT t.line_no, t.pos, t.surface, t.c0, t.c1, t.kind, t.lemma_id,
                      l.lemma, l.zipf, l.is_function,
                      k.status, k.due
               FROM tokens t
               LEFT JOIN lemmas l    ON l.id = t.lemma_id
               LEFT JOIN knowledge k ON k.lemma_id = t.lemma_id AND k.user_id = ?
               WHERE t.doc_id = ?
               ORDER BY t.line_no, t.pos""",
            (_uid(), doc_id),
        ).fetchall()


def doc_kind_counts(doc_id: int) -> dict[str, int]:
    with get_conn() as c:
        rows = c.execute(
            "SELECT kind, COUNT(*) AS n FROM tokens WHERE doc_id=? GROUP BY kind",
            (doc_id,),
        ).fetchall()
    return {r["kind"]: r["n"] for r in rows}


def lemma_first_context(lemma_id: int, doc_id: int | None = None):
    """Erste Vorkommens-Zeile eines Lemmas (fuer Karten-Kontext): (text, surface)."""
    sql = """SELECT li.text, t.surface
             FROM tokens t
             JOIN lines li ON li.doc_id = t.doc_id AND li.line_no = t.line_no
             WHERE t.lemma_id = ? {flt}
             ORDER BY t.doc_id, t.line_no, t.pos LIMIT 1"""
    params: list = [lemma_id]
    flt = ""
    if doc_id is not None:
        flt = "AND t.doc_id = ?"
        params.append(doc_id)
    with get_conn() as c:
        return c.execute(sql.format(flt=flt), params).fetchone()


def doc_lemma_summary(doc_id: int) -> list:
    """Alle Inhaltslemmata eines Dokuments mit Haeufigkeit, Status, Uebersetzung."""
    with get_conn() as c:
        return c.execute(
            """SELECT l.id AS lemma_id, l.lemma, l.zipf,
                      COUNT(*) AS cnt,
                      MIN(t.line_no) AS first_line,
                      k.status, k.fsrs, k.due,
                      d.de AS translation
               FROM tokens t
               JOIN lemmas l         ON l.id = t.lemma_id
               LEFT JOIN knowledge k ON k.lemma_id = l.id AND k.user_id = ?
               LEFT JOIN dictionary d ON d.lemma = l.lemma
               WHERE t.doc_id = ? AND t.kind = 'content'
               GROUP BY l.id, l.lemma, l.zipf, k.status, k.fsrs, k.due, d.de
               ORDER BY cnt DESC, l.zipf DESC""",
            (_uid(), doc_id),
        ).fetchall()


def lemma_stats_for_docs(doc_ids: list[int]) -> list:
    """Inhaltslemmata mehrerer (eigener) Dokumente in EINER Abfrage: doc_id, lemma_id, zipf, status, cnt.
    Genau die Felder, die coverage._compute_stats braucht (ohne Text/Übersetzung)."""
    if not doc_ids:
        return []
    uid = _uid()
    with get_conn() as c:
        return c.execute(
            """SELECT t.doc_id, l.id AS lemma_id, l.zipf, k.status, COUNT(*) AS cnt
               FROM tokens t
               JOIN documents doc    ON doc.id = t.doc_id AND doc.user_id = ?
               JOIN lemmas l         ON l.id = t.lemma_id
               LEFT JOIN knowledge k ON k.lemma_id = l.id AND k.user_id = ?
               WHERE t.doc_id = ANY(?) AND t.kind = 'content'
               GROUP BY t.doc_id, l.id, l.zipf, k.status""",
            (uid, uid, list(doc_ids)),
        ).fetchall()


def kind_counts_for_docs(doc_ids: list[int]) -> dict[int, dict[str, int]]:
    """Token-Arten je Dokument (content/function/proper) für mehrere eigene Dokumente in EINER Abfrage."""
    if not doc_ids:
        return {}
    with get_conn() as c:
        rows = c.execute(
            """SELECT t.doc_id, t.kind, COUNT(*) AS n
               FROM tokens t
               JOIN documents doc ON doc.id = t.doc_id AND doc.user_id = ?
               WHERE t.doc_id = ANY(?)
               GROUP BY t.doc_id, t.kind""",
            (_uid(), list(doc_ids)),
        ).fetchall()
    out: dict[int, dict[str, int]] = {}
    for r in rows:
        out.setdefault(r["doc_id"], {})[r["kind"]] = r["n"]
    return out


def doc_marked_function_lemmas(doc_id: int) -> list:
    """Funktions- und Eigennamen-Woerter, die der Nutzer explizit markiert hat."""
    with get_conn() as c:
        return c.execute(
            """SELECT l.id AS lemma_id, l.lemma, l.zipf,
                      COUNT(*) AS cnt,
                      MIN(t.line_no) AS first_line,
                      k.status, k.fsrs, k.due,
                      d.de AS translation
               FROM tokens t
               JOIN lemmas l         ON l.id = t.lemma_id
               JOIN knowledge k      ON k.lemma_id = l.id AND k.user_id = ?
               LEFT JOIN dictionary d ON d.lemma = l.lemma
               WHERE t.doc_id = ? AND t.kind IN ('function', 'proper')
                     AND k.status IN ('unknown', 'learning')
               GROUP BY l.id, l.lemma, l.zipf, k.status, k.fsrs, k.due, d.de
               ORDER BY cnt DESC, l.zipf DESC""",
            (_uid(), doc_id),
        ).fetchall()


def all_doc_content_counts() -> list:
    """Fuer Unlocks: (doc_id, lemma_id, lemma, zipf, cnt, status) - nur eigene Docs."""
    uid = _uid()
    with get_conn() as c:
        return c.execute(
            """SELECT t.doc_id, l.id AS lemma_id, l.lemma, l.zipf,
                      COUNT(*) AS cnt, k.status
               FROM tokens t
               JOIN lemmas l         ON l.id = t.lemma_id
               JOIN documents doc    ON doc.id = t.doc_id AND doc.user_id = ?
               LEFT JOIN knowledge k ON k.lemma_id = l.id AND k.user_id = ?
               WHERE t.kind = 'content'
               GROUP BY t.doc_id, l.id, l.lemma, l.zipf, k.status""",
            (uid, uid),
        ).fetchall()


# ─── knowledge ────────────────────────────────────────────────────────────────
def knowledge_counts() -> dict[str, int]:
    """Anzahl Lemmata je Status fuer den aktuellen Nutzer, ueber alle Dokumente (Statistik-Seite)."""
    with get_conn() as c:
        rows = c.execute(
            "SELECT status, COUNT(*) AS n FROM knowledge WHERE user_id=? GROUP BY status",
            (_uid(),),
        ).fetchall()
    return {(r["status"] or "untested"): r["n"] for r in rows}


def unknown_without_progress() -> list:
    """Lemmata, die ohne je gelernt worden zu sein (kein FSRS-Fortschritt) explizit
    auf 'unknown' stehen - z. B. pauschal per "Alle ins Deck" aufgenommen. Kandidaten
    fuer eine Reconciliation nach einer (neuen) Wortschatztest-Kalibrierung."""
    with get_conn() as c:
        return c.execute(
            """SELECT k.lemma_id, l.zipf FROM knowledge k
               JOIN lemmas l ON l.id = k.lemma_id
               WHERE k.user_id = ? AND k.status = 'unknown' AND k.fsrs IS NULL""",
            (_uid(),),
        ).fetchall()


def reset_status(lemma_ids: list[int]) -> None:
    """Setzt den Status auf 'ungetestet' (NULL) zurueck - faellt aus allen Decks,
    bis wieder ein expliziter Status gesetzt wird."""
    if not lemma_ids:
        return
    marks = ",".join("?" * len(lemma_ids))
    with get_conn() as c:
        c.execute(
            f"UPDATE knowledge SET status = NULL, updated_at = ? "
            f"WHERE user_id = ? AND lemma_id IN ({marks})",
            (now_iso(), _uid(), *lemma_ids),
        )


def set_status(lemma_id: int, status: str | None) -> None:
    with get_conn() as c:
        c.execute(
            "INSERT INTO knowledge(user_id, lemma_id, status, updated_at) "
            "VALUES(?,?,?,?) "
            "ON CONFLICT(user_id, lemma_id) DO UPDATE SET status=excluded.status, "
            "updated_at=excluded.updated_at",
            (_uid(), lemma_id, status, now_iso()),
        )


def set_status_bulk(lemma_ids: list[int], status: str) -> None:
    ts = now_iso()
    uid = _uid()
    with get_tx() as c:
        c.executemany(
            "INSERT INTO knowledge(user_id, lemma_id, status, updated_at) "
            "VALUES(?,?,?,?) "
            "ON CONFLICT(user_id, lemma_id) DO UPDATE SET status=excluded.status, "
            "updated_at=excluded.updated_at",
            [(uid, lid, status, ts) for lid in lemma_ids],
        )


def save_card(lemma_id: int, fsrs_json: str, due_iso: str, status: str) -> None:
    with get_conn() as c:
        c.execute(
            "INSERT INTO knowledge(user_id, lemma_id, status, fsrs, due, updated_at) "
            "VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(user_id, lemma_id) DO UPDATE SET "
            "status=excluded.status, fsrs=excluded.fsrs, "
            "due=excluded.due, updated_at=excluded.updated_at",
            (_uid(), lemma_id, status, fsrs_json, due_iso, now_iso()),
        )


def get_knowledge(lemma_id: int):
    with get_conn() as c:
        return c.execute(
            "SELECT * FROM knowledge WHERE user_id=? AND lemma_id=?",
            (_uid(), lemma_id),
        ).fetchone()


def due_cards(doc_id: int | None = None, include_new: bool = True) -> list:
    """Faellige Lernkarten, optional auf ein Dokument beschraenkt."""
    now = now_iso()
    uid = _uid()
    # (k.due IS NULL) als Sortier-Spalte: bei SELECT DISTINCT muss jede
    # ORDER-BY-Expression in der SELECT-Liste stehen (Postgres-Pflicht).
    # 0/false (faellig) vor 1/true (neu) -> in SQLite und Postgres gleich.
    base = """SELECT DISTINCT l.id AS lemma_id, l.lemma, l.zipf,
                     k.status, k.fsrs, k.due, d.de AS translation,
                     (k.due IS NULL) AS due_is_null
              FROM lemmas l
              JOIN knowledge k       ON k.lemma_id = l.id AND k.user_id = ?
              LEFT JOIN dictionary d ON d.lemma = l.lemma
              {join}
              WHERE ( (k.status='learning' AND k.due IS NOT NULL AND k.due <= ?)
                      {newpart} )
              {docfilter}
              ORDER BY due_is_null, k.due"""
    newpart = "OR (k.status='unknown')" if include_new else ""
    join, docfilter, params = "", "", [uid, now]
    if doc_id is not None:
        join = "JOIN tokens t ON t.lemma_id = l.id"
        docfilter = "AND t.doc_id = ?"
        params.append(doc_id)
    with get_conn() as c:
        return c.execute(base.format(join=join, newpart=newpart, docfilter=docfilter),
                         params).fetchall()


def due_counts_by_doc() -> dict[int, int]:
    """Anzahl faelliger/neuer Karten je Dokument (nur eigene Docs)."""
    now = now_iso()
    uid = _uid()
    with get_conn() as c:
        rows = c.execute(
            """SELECT t.doc_id AS doc_id, COUNT(DISTINCT l.id) AS n
               FROM lemmas l
               JOIN knowledge k   ON k.lemma_id = l.id AND k.user_id = ?
               JOIN tokens t      ON t.lemma_id = l.id
               JOIN documents doc ON doc.id = t.doc_id AND doc.user_id = ?
               WHERE (k.status='learning' AND k.due IS NOT NULL AND k.due <= ?)
                     OR (k.status='unknown')
               GROUP BY t.doc_id""",
            (uid, uid, now),
        ).fetchall()
    return {r["doc_id"]: r["n"] for r in rows}


def knowledge_stats() -> dict:
    with get_conn() as c:
        rows = c.execute(
            "SELECT status, COUNT(*) AS n FROM knowledge "
            "WHERE user_id=? AND status IS NOT NULL GROUP BY status",
            (_uid(),),
        ).fetchall()
    return {r["status"]: r["n"] for r in rows}


# ─── dictionary ───────────────────────────────────────────────────────────────
def dict_lookup(lemmas: list[str]) -> dict[str, str]:
    if not lemmas:
        return {}
    out: dict[str, str] = {}
    with get_conn() as c:
        for i in range(0, len(lemmas), 500):
            chunk = lemmas[i : i + 500]
            marks = ",".join("?" * len(chunk))
            rows = c.execute(
                f"SELECT lemma, de FROM dictionary WHERE lemma IN ({marks})", chunk
            ).fetchall()
            out.update({r["lemma"]: r["de"] for r in rows})
    return out


def dict_store(entries: dict[str, str], source: str) -> int:
    """Speichert Uebersetzungen; ueberschreibt vorhandene nicht (ausser manuell)."""
    rows = [(lemma, de, source) for lemma, de in entries.items() if lemma and de]
    if not rows:
        return 0
    if source == "manuell":
        sql = ("INSERT INTO dictionary(lemma, de, source) VALUES(?,?,?) "
               "ON CONFLICT(lemma) DO UPDATE SET de=excluded.de, source=excluded.source")
    else:
        sql = "INSERT INTO dictionary(lemma, de, source) VALUES(?,?,?) ON CONFLICT(lemma) DO NOTHING"
    with get_tx() as c:
        c.executemany(sql, rows)
    dict_size_invalidate()
    return len(rows)


# Das Wörterbuch ist für alle Nutzer gemeinsam und ändert sich selten; COUNT(*) über ~500k Zeilen ist teuer.
_DICT_SIZE_TTL = 600.0
_dict_size_cache: tuple[float, int] | None = None


def dict_size_invalidate() -> None:
    global _dict_size_cache
    _dict_size_cache = None


def dict_size() -> int:
    global _dict_size_cache
    hit = _dict_size_cache
    if hit is not None and time.monotonic() - hit[0] < _DICT_SIZE_TTL:
        return hit[1]
    with get_conn() as c:
        n = c.execute("SELECT COUNT(*) AS n FROM dictionary").fetchone()["n"]
    _dict_size_cache = (time.monotonic(), n)
    return n


# ─── test_answers ─────────────────────────────────────────────────────────────
def save_test_answer(
    session: str, word: str, zipf: float, pseudo: bool, answer: bool,
    confirmed: bool | None = None,
):
    with get_conn() as c:
        c.execute(
            "INSERT INTO test_answers(user_id, session, word, zipf, pseudo, answer, confirmed) "
            "VALUES(?,?,?,?,?,?,?)",
            (_uid(), session, word, zipf, int(pseudo), int(answer),
             None if confirmed is None else int(confirmed)),
        )


def get_test_answers(session: str) -> list:
    with get_conn() as c:
        return c.execute(
            "SELECT * FROM test_answers WHERE user_id=? AND session=?",
            (_uid(), session),
        ).fetchall()


def delete_all_user_data() -> None:
    """Alle Daten des aktuellen Nutzers löschen – nie die anderer Nutzer.
    Gemeinsam genutzt (bleibt): lemmas, dictionary."""
    uid = _uid()
    with get_tx() as c:
        c.execute("DELETE FROM tokens WHERE doc_id IN (SELECT id FROM documents WHERE user_id=?)", (uid,))
        c.execute("DELETE FROM lines WHERE doc_id IN (SELECT id FROM documents WHERE user_id=?)", (uid,))
        for t in ("documents", "knowledge", "test_answers", "meta"):
            c.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
