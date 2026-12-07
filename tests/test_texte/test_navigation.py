"""Die Tab-Leiste ist überall sichtbar (auch im Wortschatztest) und markiert den passenden Tab."""
import re

import pytest
from fastapi.testclient import TestClient

from core import db
from core import vocab_model as vm
from tests.conftest import PUBLIC_TABLES, truncate


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES)
    db.set_current_user("local")
    vm.save_model({"a": 1.8, "b": 4.2, "g": 0.0})
    yield
    db.set_current_user(None)


@pytest.fixture
def client():
    from web.main import app

    return TestClient(app)


def aktiv(html: str) -> list[str]:
    """Namen der als aktiv markierten Tabs."""
    return re.findall(r'<a href="[^"]*" class="on"><span>[^<]*</span>([^<]+)</a>', html)


def _doc() -> int:
    from core.importers import parse_pasted
    from core.pipeline import ingest_document

    return ingest_document("T", "text", parse_pasted("The fox jumps over the lazy dog near the river."))


@pytest.mark.parametrize("pfad,tab", [
    ("/", "Bibliothek"), ("/einstellungen", "Profil"), ("/statistik", "Profil"), ("/lexikon", "Lexikon"),
    ("/import", "Hinzufügen"), ("/learn", "Lernen"), ("/test", "Test"), ("/unlocks", "Bibliothek"),
])
def test_aktiver_tab_der_hauptseiten(client, pfad, tab):
    r = client.get(pfad)
    assert r.status_code == 200
    assert aktiv(r.text) == [tab], pfad


@pytest.mark.parametrize("unterseite", ["", "/deck", "/quiz"])
def test_dokumentseiten_markieren_bibliothek(client, unterseite):
    doc = _doc()
    html = client.get(f"/doc/{doc}{unterseite}").text
    assert aktiv(html) == ["Bibliothek"]


def test_wortschatztest_zeigt_tabs_und_pause_banner(client):
    client.post("/test/start")
    html = client.get("/test").text
    assert 'class="tabbar"' in html and aktiv(html) == ["Test"]
    lib = client.get("/").text
    assert "Wortschatztest pausiert" in lib


def test_bedeutungsfrage_hat_tabs_und_pause_banner(client, monkeypatch):
    item = {"word": "house", "zipf": 6.0, "pseudo": False}
    monkeypatch.setattr(vm, "make_test_items", lambda seed=None, **k: [item] * 10)
    monkeypatch.setattr(db, "dict_lookup", lambda words: {"house": "Haus"})
    monkeypatch.setattr(vm, "mc_options", lambda *a, **k: ["Haus", "Maus", "Laus", "Baum"])
    client.post("/test/start")
    client.post("/test/answer", data={"known": "1"})        # „Kenne ich“ -> Bedeutungsfrage
    html = client.get("/test").text
    assert "Haus" in html and "/test/confirm" in html       # wirklich die Bedeutungsfrage
    assert 'class="tabbar"' in html and aktiv(html) == ["Test"]
    assert "Wortschatztest pausiert" in client.get("/").text
