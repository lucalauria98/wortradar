"""Texte-Bereich (ehemals wortradar): Import, Abdeckung, Lernen, Nutzertrennung."""
import pytest

from core import db, srs
from core.coverage import doc_stats, unlock_words, quiz_candidates, global_roi_words
from core.importers import parse_pasted, parse_srt
from core.pipeline import ingest_document
from tests.conftest import PUBLIC_TABLES, truncate

TEXT = """The quick brown fox jumps over the lazy dog.
Serendipity is a delightful word that few people use.
The dog was not amused by the ephemeral fox."""


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES)
    db.set_current_user("anna")
    yield
    db.set_current_user(None)


def test_text_wird_zerlegt_und_bewertet():
    doc = ingest_document("Fuchs", "text", parse_pasted(TEXT))
    s = doc_stats(doc)
    assert s.n_content_lemmas > 5
    assert 0 < s.coverage <= 1
    lemmas = {r["lemma"] for r in db.doc_lemma_summary(doc)}
    assert {"fox", "dog", "serendipity"} <= lemmas


def test_untertitel_behalten_zeitstempel():
    srt = "1\n00:00:01,000 --> 00:00:02,000\nHello there\n\n2\n00:00:03,500 --> 00:00:04,000\nGeneral Kenobi\n"
    doc = ingest_document("Film", "film", parse_srt(srt))
    zeilen = db.get_lines(doc)
    assert [z["text"] for z in zeilen] == ["Hello there", "General Kenobi"]
    assert zeilen[1]["t_start"] == pytest.approx(3.5)


def test_freischalt_woerter_und_quiz():
    doc = ingest_document("Fuchs", "text", parse_pasted(TEXT))
    assert unlock_words(doc)                    # es gibt Wörter, die die Abdeckung heben
    assert quiz_candidates(doc)
    assert global_roi_words()


def test_lernen_mit_fsrs():
    doc = ingest_document("Fuchs", "text", parse_pasted(TEXT))
    lid = next(r["lemma_id"] for r in db.doc_lemma_summary(doc) if r["lemma"] == "serendipity")
    srs.start_learning([lid])
    assert any(c["lemma_id"] == lid for c in db.due_cards(doc))


def test_nutzer_sehen_nur_eigene_dokumente():
    ingest_document("Annas Text", "text", parse_pasted(TEXT))
    db.set_current_user("ben")
    assert db.list_documents() == []
    ingest_document("Bens Text", "text", parse_pasted("Hello world"))
    assert [d["title"] for d in db.list_documents()] == ["Bens Text"]
    db.set_current_user("anna")
    assert [d["title"] for d in db.list_documents()] == ["Annas Text"]
