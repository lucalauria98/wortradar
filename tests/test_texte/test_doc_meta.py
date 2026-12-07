"""Titel und Interpret eigener Texte nachträglich ändern."""
import pytest
from fastapi.testclient import TestClient

from core import db
from tests.conftest import PUBLIC_TABLES, truncate


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES)
    db.set_current_user("local")           # die Routen laufen ohne Login als „local“
    yield
    db.set_current_user(None)


@pytest.fixture
def client():
    from web.main import app

    return TestClient(app)


def test_titel_und_interpret_aendern(client):
    doc = db.create_document("Alt", "text", "Wer")
    r = client.post(f"/doc/{doc}/meta", data={"title": " Neu ", "artist": "Band"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/doc/{doc}"
    d = db.get_document(doc)
    assert (d["title"], d["artist"]) == ("Neu", "Band")


def test_leerer_titel_aendert_nichts_leerer_interpret_loescht(client):
    doc = db.create_document("Alt", "text", "Wer")
    client.post(f"/doc/{doc}/meta", data={"title": "  ", "artist": "X"})
    d = db.get_document(doc)
    assert (d["title"], d["artist"]) == ("Alt", "Wer")
    client.post(f"/doc/{doc}/meta", data={"title": "Alt", "artist": ""})
    assert db.get_document(doc)["artist"] is None


def test_fremdes_dokument_bleibt_unberuehrt(client):
    db.set_current_user("anna")
    doc = db.create_document("Annas Text", "text", "Anna")
    db.set_current_user("local")
    assert db.update_document_meta(doc, "Gekapert", "Ich") is False
    db.set_current_user("anna")
    d = db.get_document(doc)
    assert (d["title"], d["artist"]) == ("Annas Text", "Anna")


def test_formular_auf_der_dokumentseite(client):
    doc = db.create_document("Mein Titel", "text", "Ich")
    html = client.get(f"/doc/{doc}").text
    assert "Titel/Interpret bearbeiten" in html and f'action="/doc/{doc}/meta"' in html
    assert 'value="Mein Titel"' in html
