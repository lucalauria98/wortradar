"""Mein Lexikon (ehemals personalLexikon): Wörter sammeln ohne Duplikate, pro Nutzer getrennt."""
import pytest

import lexikon
from core import db, pg
from core.coverage import doc_stats
from core.importers import parse_pasted
from core.pipeline import ingest_document
from tests.conftest import PUBLIC_TABLES, truncate


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES + ", lexikon")
    db.set_current_user("anna")
    yield
    db.set_current_user(None)


def test_keine_duplikate_wie_im_alten_skript():
    assert lexikon.add_words(["Haus", "haus", "Baum"], "it") == (2, 0)
    assert lexikon.add_words(["baum", "Auto"], "it") == (1, 1)
    assert lexikon.export_txt("it") == "auto\nbaum\nhaus\n"


def test_italienisch_wird_auf_grundformen_gebracht():
    new, _ = lexikon.add_text("Ti amo, l'amore è forte", "it")
    assert new >= 4
    ws = {w["word"] for w in lexikon.words("it")}
    assert {"amare", "amore", "essere"} <= ws


def test_englisch_zaehlt_als_bekannt_in_texten():
    doc = ingest_document("Fuchs", "text", parse_pasted("The ephemeral fox jumps over the serendipitous dog."))
    vorher = doc_stats(doc).coverage
    lexikon.add_text("ephemeral serendipitous fox dog jump", "en")
    assert doc_stats(doc).coverage > vorher
    assert "ephemeral" in {w["word"] for w in lexikon.words("en")}


def test_jeder_sieht_nur_sein_lexikon():
    lexikon.add_words(["casa"], "it")
    db.set_current_user("ben")
    assert lexikon.words("it") == []
    lexikon.add_words(["cane"], "it")
    db.set_current_user("anna")
    assert [w["word"] for w in lexikon.words("it")] == ["casa"]
    assert pg.current_user() == "anna"
