"""Gemeinsame Test-Einrichtung: echter Postgres über DATABASE_URL (siehe docs/ENTWICKLUNG.md)."""
import psycopg2
import pytest

from core import pg

PUBLIC_TABLES = "tokens, lines, documents, knowledge, lemmas, dictionary, test_answers, meta"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    pg.migrate()


def truncate(sql_tables: str) -> None:
    raw = psycopg2.connect(pg.dsn())
    raw.autocommit = True
    raw.cursor().execute(f"TRUNCATE {sql_tables} RESTART IDENTITY CASCADE")
    raw.close()
