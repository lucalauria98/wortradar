"""Wortschatztest-Modell: Level-Aufteilung und Deck-Reconciliation nach Kalibrierung."""
import pytest

from core import db
from core import vocab_model as vm
from core.importers import parse_pasted
from core.pipeline import ingest_document
from tests.conftest import PUBLIC_TABLES, truncate

TEXT = "The quick brown fox jumps over the lazy dog near the riverbank every single morning."


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES)
    db.set_current_user("anna")
    yield
    db.set_current_user(None)


def test_level_grenzen_15_20_rest():
    total = len(vm.make_test_items(seed=1))
    assert vm.level_bounds(1, total) == (0, 15)
    assert vm.level_bounds(2, total) == (15, 35)
    assert vm.level_bounds(3, total) == (35, total)


def test_reconciliation_setzt_nie_gelernte_woerter_zurueck():
    doc = ingest_document("Fuchs", "text", parse_pasted(TEXT))
    rows = {r["lemma"]: r["lemma_id"] for r in db.doc_lemma_summary(doc)}
    fox_id, dog_id = rows["fox"], rows["dog"]

    # Beide pauschal (z. B. per "Alle ins Deck") auf unbekannt gesetzt, ohne je gelernt zu haben.
    db.set_status_bulk([fox_id, dog_id], "unknown")
    # "dog" wurde zusaetzlich schon wirklich gelernt (FSRS-Fortschritt vorhanden).
    db.save_card(dog_id, '{"stability": 1}', "2030-01-01T00:00:00+00:00", "unknown")

    # Modell, das (fast) jedes reale Wort als klar bekannt einstuft.
    params = {"a": 5.0, "b": 1.0, "g": 0.0}
    n = vm.reconcile_status_after_calibration(params)

    assert n == 1
    assert db.get_knowledge(fox_id)["status"] is None       # pauschal -> zurueckgesetzt
    assert db.get_knowledge(dog_id)["status"] == "unknown"  # echter Fortschritt -> bleibt
