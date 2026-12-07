"""core/pg: Verbindungen überleben das Ende ihres Threads (AnyIO beendet Worker-Threads nach 10 s Leerlauf)."""
import contextvars
import threading

import pytest

from core import pg, profiling


def _in_thread(fn, *args):
    """fn in einem eigenen Thread mit Kopie des Kontexts ausführen (wie der Threadpool von FastAPI) und warten."""
    ctx = contextvars.copy_context()
    err = []

    def run():
        try:
            ctx.run(fn, *args)
        except BaseException as e:  # noqa: BLE001
            err.append(e)

    t = threading.Thread(target=run)
    t.start()
    t.join()
    if err:
        raise err[0]


@pytest.fixture(autouse=True)
def sauber():
    pg.reset_connections()
    yield
    pg.reset_connections()


def test_verbindung_wird_nach_thread_ende_wiederverwendet():
    counter = profiling.begin()
    raws = {}

    def work(name):
        with pg.as_user("local"):
            c = pg.connection("songs")
            c.execute("SELECT 1")
            raws[name] = c.raw

    _in_thread(work, "a")
    _in_thread(work, "b")
    assert raws["a"] is raws["b"]
    assert counter["connects"] == 1


def test_gleichzeitige_threads_bekommen_verschiedene_verbindungen():
    raws = {}
    beide_da, fertig = threading.Barrier(3), threading.Event()   # 2 Threads + dieser Test

    def work(name):
        c = pg.connection("songs")
        raws[name] = c.raw
        beide_da.wait(timeout=5)
        fertig.wait(timeout=5)

    ctx = contextvars.copy_context()
    ts = [threading.Thread(target=lambda n=n: ctx.copy().run(work, n)) for n in ("a", "b")]
    for t in ts:
        t.start()
    beide_da.wait(timeout=5)
    fertig.set()
    for t in ts:
        t.join()
    assert raws["a"] is not raws["b"]


def test_bereiche_bleiben_getrennt():
    with pg.as_user("local"):
        a = pg.connection("songs")
        b = pg.connection("public")
        assert a is not b
        assert a.execute("SHOW search_path").fetchone()[0].startswith("songs")
        assert b.execute("SHOW search_path").fetchone()[0] == "public"


def test_thread_in_transaktion_gestorben_wird_nicht_wiederverwendet():
    counter = profiling.begin()
    raws = {}

    def kaputt():
        c = pg.connection("songs")
        c.begin()                       # stirbt mitten in der Transaktion
        raws["a"] = c.raw

    def danach():
        with pg.as_user("local"):
            c = pg.connection("songs")
            c.execute("SELECT 1")
            raws["b"] = c.raw

    _in_thread(kaputt)
    _in_thread(danach)
    assert raws["a"] is not raws["b"]
    assert raws["a"].closed                       # wurde geschlossen (der Server rollt zurück)
    assert counter["connects"] == 2               # die tote Verbindung wurde NICHT wiederverwendet


def test_nutzer_wird_bei_wiederverwendung_neu_gemeldet():
    """Eine Verbindung, die ein anderer Thread für Nutzer A benutzt hat, meldet für B den richtigen Nutzer."""
    seen = {}

    def work(name, uid):
        with pg.as_user(uid):
            c = pg.connection("public")
            seen[name] = (c.raw, c.execute("SELECT current_setting('app.user_id')").fetchone()[0])

    _in_thread(work, "a", "nutzer-a")
    _in_thread(work, "b", "nutzer-b")
    assert seen["a"][0] is seen["b"][0]
    assert seen["a"][1] == "nutzer-a" and seen["b"][1] == "nutzer-b"


def test_lese_abfrage_wird_nach_verbindungsabbruch_wiederholt():
    with pg.as_user("local"):
        c = pg.connection("public")
        pid = c.execute("SELECT pg_backend_pid()").fetchone()[0]
        # Verbindung vom Server aus beenden (wie ein Supabase-Pooler, der Leerlauf kappt)
        killer = pg.Conn(pg._connect_raw(), "public", None)
        killer.execute("SELECT pg_terminate_backend(%s)" % pid)
        killer.raw.close()
        assert c.execute("SELECT 42").fetchone()[0] == 42          # neu verbunden + wiederholt
        assert c.execute("SELECT pg_backend_pid()").fetchone()[0] != pid


def test_freiliste_ist_begrenzt():
    n = pg.MAX_FREE_PER_AREA + 3
    start, ende = threading.Barrier(n + 1), threading.Event()
    raws = []

    def work():
        raws.append(pg.connection("songs").raw)
        start.wait(timeout=10)
        ende.wait(timeout=10)

    ctx = contextvars.copy_context()
    ts = [threading.Thread(target=lambda: ctx.copy().run(work)) for _ in range(n)]
    for t in ts:
        t.start()
    start.wait(timeout=10)
    ende.set()
    for t in ts:
        t.join()
    pg.connection("songs")                          # löst das Einsammeln aus
    with pg._lock:
        assert len(pg._free["songs"]) <= pg.MAX_FREE_PER_AREA
    assert sum(1 for r in raws if r.closed) >= 3     # der Überschuss wurde geschlossen


def test_reset_schliesst_alles():
    c = pg.connection("songs")
    raw = c.raw
    pg.reset_connections()
    assert raw.closed
    assert pg.connection("songs") is not c
