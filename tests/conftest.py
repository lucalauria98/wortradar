"""Gemeinsame Test-Einrichtung: echter Postgres über DATABASE_URL (siehe docs/ENTWICKLUNG.md)."""
import os
from urllib.parse import urlparse

import psycopg2
import pytest


def _schutzsperre() -> None:
    """Tests leeren Tabellen (TRUNCATE): nur gegen eine lokale Datenbank, deren Name mit wr_test beginnt.

    Schützt Supabase, Lucas lokale Echtdaten (``wortradar``) und die Spielwiese (``wr_dev``).
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        pytest.exit("DATABASE_URL fehlt. Tests nur gegen lokale Test-DB, z. B. "
                    "DATABASE_URL=postgresql://localhost:5432/wr_test (siehe docs/ENTWICKLUNG.md).", returncode=2)
    u = urlparse(url)
    host = u.hostname or ""
    name = u.path.lstrip("/")
    if host not in ("", "localhost", "127.0.0.1") and os.environ.get("WR_ALLOW_REMOTE_TEST_DB") != "1":
        pytest.exit(f"Tests nur gegen lokale Test-DB (Name beginnt mit wr_test), nicht gegen Host „{host}“.",
                    returncode=2)
    if not name.startswith("wr_test"):
        pytest.exit(f"Tests nur gegen lokale Test-DB (Name beginnt mit wr_test), nicht gegen „{name}“.",
                    returncode=2)


_schutzsperre()

# Tests lesen nie die .env (Zugangsdaten, Login-Zwang): songs.config.load_env() wird damit zum No-op.
os.environ["WR_NO_DOTENV"] = "1"
for _name in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "GROQ_API_KEY", "ADMIN_EMAILS"):
    os.environ[_name] = ""
os.environ["WORTRADAR_WORKER"] = "0"

from core import pg  # noqa: E402  (erst nach der Schutzsperre importieren)

PUBLIC_TABLES = "tokens, lines, documents, knowledge, lemmas, dictionary, test_answers, meta"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    pg.migrate()


def clear_caches() -> None:
    """Prozess-Caches leeren, damit ein Test nie Werte des vorherigen sieht (Modell, Wörterbuchgröße …)."""
    from core import db, vocab_model  # noqa: PLC0415

    vocab_model.forget_model_cache()
    db.dict_size_invalidate()
    from songs import translate  # noqa: PLC0415

    translate.config_reset()


def truncate(sql_tables: str) -> None:
    raw = psycopg2.connect(pg.dsn())
    raw.autocommit = True
    raw.cursor().execute(f"TRUNCATE {sql_tables} RESTART IDENTITY CASCADE")
    raw.close()
    clear_caches()
