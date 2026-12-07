"""Messwerkzeug core/profiling: zählt Abfragen beider DB-Schichten, auch aus anderen Threads."""
import contextvars
import threading

from core import db, pg, profiling


def test_ohne_begin_wird_nichts_gezaehlt():
    profiling._counter.set(None)
    profiling.count_query()          # darf nicht fehlschlagen
    assert profiling.current() is None


def test_pg_und_db_zaehlen_abfragen():
    counter = profiling.begin()
    with pg.as_user("local"):
        pg.connection("public").execute("SELECT 1")
    assert counter["queries"] >= 1
    before = counter["queries"]
    with db.get_conn() as c:
        c.execute("SELECT 1")
    assert counter["queries"] == before + 1


def test_zaehler_gilt_auch_im_thread():
    counter = profiling.begin()
    ctx = contextvars.copy_context()          # so startet auch der Threadpool von FastAPI

    def work():
        profiling.count_query()
        profiling.count_connect("public", 12.5)

    t = threading.Thread(target=lambda: ctx.run(work))
    t.start()
    t.join()
    assert counter["queries"] == 1 and counter["connects"] == 1
    assert counter["connect_ms"] == 12.5
    assert profiling.summary(counter) == "1 Abfragen · 1 neue Verbindungen"
