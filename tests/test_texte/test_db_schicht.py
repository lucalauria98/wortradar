"""core/db: Autocommit (1 Roundtrip pro Abfrage), Transaktionen, Schutz fremder Dokumente."""
import pytest

from core import db, profiling
from core.importers import parse_pasted
from core.pipeline import ingest_document
from tests.conftest import PUBLIC_TABLES, truncate


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES)
    db.set_current_user("anna")
    yield
    db.set_current_user(None)


def test_eine_abfrage_ist_eine_abfrage():
    counter = profiling.begin()
    db.list_documents()
    assert counter["queries"] == 1


def test_connection_ist_im_autocommit():
    with db.get_conn() as c:
        assert c._r.autocommit is True


def test_get_tx_schreibt_alles_oder_nichts():
    doc = db.create_document("T", "text")
    # 150 Zeilen sind mehr als eine execute_batch-Seite (100): die letzte verletzt den Primärschlüssel.
    rows = [(i, f"zeile {i}", None) for i in range(150)] + [(0, "doppelt", None)]
    with pytest.raises(Exception):
        db.insert_lines(doc, rows)
    assert db.get_lines(doc) == []                  # nichts davon ist hängen geblieben
    db.insert_lines(doc, rows[:150])                 # die Verbindung ist danach weiter benutzbar
    assert len(db.get_lines(doc)) == 150


def test_fremdes_dokument_kann_nicht_geloescht_werden():
    doc = ingest_document("Annas Text", "text", parse_pasted("The quick brown fox jumps."))
    db.set_current_user("ben")
    db.delete_document(doc)                          # gehört Anna
    db.set_current_user("anna")
    assert [d["id"] for d in db.list_documents()] == [doc]
    assert db.get_lines(doc) and db.doc_kind_counts(doc)       # Zeilen und Tokens sind noch da


def test_eigenes_dokument_wird_komplett_geloescht():
    doc = ingest_document("Annas Text", "text", parse_pasted("The quick brown fox jumps."))
    db.delete_document(doc)
    assert db.list_documents() == []
    assert db.get_lines(doc) == [] and db.doc_kind_counts(doc) == {}


def test_dict_store_regeln():
    assert db.dict_store({"house": "Haus", "": "leer", "x": ""}, "ki") == 1          # leere werden übersprungen
    assert db.dict_store({"house": "Heim"}, "ki") == 1                               # zählt Versuche …
    assert db.dict_lookup(["house"]) == {"house": "Haus"}                            # … überschreibt aber nicht
    assert db.dict_store({"house": "Heim"}, "manuell") == 1
    assert db.dict_lookup(["house"]) == {"house": "Heim"}                            # manuell gewinnt
    assert db.dict_store({}, "ki") == 0


def test_set_status_bulk():
    doc = ingest_document("T", "text", parse_pasted("The quick brown fox jumps over the lazy dog."))
    ids = [r["lemma_id"] for r in db.doc_lemma_summary(doc)][:3]
    db.set_status_bulk(ids, "unknown")
    assert all(db.get_knowledge(i)["status"] == "unknown" for i in ids)
    db.set_status_bulk([], "known")                  # leere Liste ist kein Fehler
