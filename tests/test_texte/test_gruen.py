"""Regel „grün = nirgends einzeln abgefragt“: ein Wort, das im Text grün angezeigt wird, taucht weder im Quiz noch
bei den Lernvorschlägen noch im Deck auf – und ein Klick färbt alle Vorkommen."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import db
from core import vocab_model as vm
from core.coverage import (GREEN_P, doc_analysis, doc_stats, global_roi_words, is_green, quiz_candidates,
                           unlock_words)
from tests.conftest import PUBLIC_TABLES, truncate

# Modell a=1.8, b=4.2: p(zipf 5.5) ≈ 0.91 (grün) · p(3.8) ≈ 0.33 (rot, im Quiz) · p(2.0) ≈ 0.04 (rot, zu selten fürs Quiz)
MODELL = {"a": 1.8, "b": 4.2, "g": 0.0}
LEMMAS = [("green", 5.5), ("redmid", 3.8), ("redlow", 2.0), ("known", 5.0), ("unkn", 5.0)]


@pytest.fixture(autouse=True)
def leer():
    truncate(PUBLIC_TABLES)
    db.set_current_user("local")           # die Routen laufen ohne Login als „local“
    vm.save_model(MODELL)
    yield
    db.set_current_user(None)


def _doc(counts: dict[str, int]) -> tuple[int, dict[str, int]]:
    """Dokument mit je `counts[lemma]` Inhalts-Tokens; liefert (doc_id, lemma -> lemma_id)."""
    ids = db.upsert_lemmas([(lem, z, 0) for lem, z in LEMMAS])
    doc = db.create_document("T", "text")
    rows, pos = [], 0
    for lem, n in counts.items():
        for _ in range(n):
            rows.append((doc, 0, pos, lem, pos * 10, pos * 10 + len(lem), ids[lem], "content"))
            pos += 1
    db.insert_lines(doc, [(0, " ".join(r[3] for r in rows), None)])
    db.insert_tokens(rows)
    return doc, ids


# ── die Regel selbst ────────────────────────────────────────────────────────
def _alte_regel(status, p):
    if status in ("known", "ignored"):
        return True
    if status in ("unknown", "learning"):
        return False
    return p >= 0.5


@pytest.mark.parametrize("status", ["known", "ignored", "unknown", "learning", None])
@pytest.mark.parametrize("p", [0.0, 0.1, 0.49, 0.5, 0.9, 1.0])
def test_is_green_wie_die_alte_regel(status, p):
    assert is_green(status, p) == _alte_regel(status, p)


def test_green_p_ist_0_5_und_word_known_nutzt_is_green():
    from web.main import word_known

    assert GREEN_P == 0.5
    for status in ("known", "ignored", "unknown", "learning", None):
        for p in (0.0, 0.49, 0.5, 1.0):
            assert word_known({"status": status, "p": p}) == is_green(status, p)


# ── Listen ──────────────────────────────────────────────────────────────────
def test_gruene_woerter_werden_nirgends_vorgeschlagen():
    doc, ids = _doc({"green": 6, "redmid": 3, "redlow": 2})
    quiz = {c["lemma"] for c in quiz_candidates(doc)}
    unlock = {w["lemma"] for w in unlock_words(doc)}
    roi = {w["lemma"] for w in global_roi_words()}
    assert "green" not in quiz | unlock | roi
    assert quiz == {"redmid"}                       # redlow: p < QUIZ_P_MIN, bleibt rot ohne Frage
    assert {"redmid", "redlow"} <= unlock
    assert {"redmid", "redlow"} <= roi


def test_gruenes_wort_nicht_im_deck():
    from web.extras import deck_rows

    doc, ids = _doc({"green": 6, "redmid": 3, "redlow": 2})
    lemmas = {r["lemma"] for r in deck_rows(doc, include_unsure=True)}
    assert lemmas == {"redmid", "redlow"}
    db.set_status(ids["green"], "unknown")          # explizit ins Deck genommen: dann ist es rot und erscheint
    assert "green" in {r["lemma"] for r in deck_rows(doc, include_unsure=False)}


def test_bekannt_unbekannt_ignoriert_im_quiz_und_in_den_vorschlaegen():
    doc, ids = _doc({"known": 4, "unkn": 4, "redmid": 3})
    db.set_status(ids["known"], "known")
    db.set_status(ids["unkn"], "unknown")
    assert {c["lemma"] for c in quiz_candidates(doc)} == {"redmid"}      # mit Status wird nie gefragt
    unlock = {w["lemma"] for w in unlock_words(doc)}
    assert "unkn" in unlock and "known" not in unlock


def test_lernender_status_bleibt_rot_und_wird_vorgeschlagen():
    doc, ids = _doc({"green": 5, "redmid": 3})
    db.set_status(ids["green"], "learning")
    assert "green" in {w["lemma"] for w in unlock_words(doc)}


def test_wort_zeigt_im_text_dieselbe_farbe_wie_die_listen():
    from web.main import word_known

    doc, ids = _doc({"green": 6, "redmid": 3, "redlow": 2})
    lines, _ = doc_analysis(doc)
    farbe = {t["lemma"]: word_known(t) for lv in lines for t in lv.tokens}
    assert farbe == {"green": True, "redmid": False, "redlow": False}


# ── Zahlen ──────────────────────────────────────────────────────────────────
def test_wörter_bis_98_zaehlt_nur_rote_woerter():
    doc, _ = _doc({"green": 10, "redmid": 1})
    s = doc_stats(doc)
    # Abdeckung bleibt die erwartete (Σp/N), unabhängig von der Grün-Regel
    p_green = vm.effective_p(None, 5.5, MODELL)
    p_red = vm.effective_p(None, 3.8, MODELL)
    assert s.coverage == pytest.approx((10 * p_green + p_red) / 11)
    assert s.words_to_98 == 1                       # es gibt nur EIN rotes Wort; grüne zählen nicht mit
    assert s.words_to_95 == 1


def test_abdeckung_aendert_sich_durch_die_regel_nicht():
    doc, ids = _doc({"green": 6, "redmid": 3, "redlow": 2})
    p = {l: vm.effective_p(None, z, MODELL) for l, z in LEMMAS}
    erwartet = (6 * p["green"] + 3 * p["redmid"] + 2 * p["redlow"]) / 11
    assert doc_stats(doc).coverage == pytest.approx(erwartet)


# ── Klick färbt alle Vorkommen ──────────────────────────────────────────────
@pytest.fixture
def client():
    from web.main import app

    return TestClient(app)


def test_toggle_setzt_den_gewuenschten_zustand(client):
    doc, ids = _doc({"redmid": 3})
    lid = ids["redmid"]
    assert client.post(f"/word/{lid}/toggle", json={"known": True}).json() == {"known": True}
    assert db.get_knowledge(lid)["status"] == "known"
    assert client.post(f"/word/{lid}/toggle", json={"known": True}).json() == {"known": True}      # idempotent
    assert db.get_knowledge(lid)["status"] == "known"
    assert client.post(f"/word/{lid}/toggle", json={"known": False}).json() == {"known": False}
    assert db.get_knowledge(lid)["status"] == "unknown"


def test_toggle_rueckfall_auf_was_known(client):
    doc, ids = _doc({"redmid": 3})
    lid = ids["redmid"]
    assert client.post(f"/word/{lid}/toggle", json={"was_known": False}).json() == {"known": True}
    assert client.post(f"/word/{lid}/toggle", json={"was_known": True}).json() == {"known": False}


def test_seite_zeigt_alle_vorkommen_eines_wortes_gleich(client):
    doc, ids = _doc({"green": 4, "redmid": 3})
    html = client.get(f"/doc/{doc}").text
    gruen = html.count(f'data-lid="{ids["green"]}"')
    rot = html.count(f'data-lid="{ids["redmid"]}"')
    assert (gruen, rot) == (4, 3)
    spans = re.findall(r'class="w (known|unknown)"\s+data-lid="(\d+)"', html)
    assert len(spans) == 7                              # alle 7 Vorkommen haben Klasse und lemma_id
    assert all(k == ("known" if lid == str(ids["green"]) else "unknown") for k, lid in spans)


def test_javascript_sendet_den_gewuenschten_zustand_und_faerbt_alle():
    js = (Path(__file__).resolve().parents[2] / "web" / "static" / "app.js").read_text()
    assert "known: wantKnown" in js and "was_known" not in js
    assert "querySelectorAll(`.w[data-lid=" in js            # alle Vorkommen
    assert "ids.forEach((id) => setKnown(id, false))" in js   # auch die Passage-Markierung


# ── Quiz-Seite ──────────────────────────────────────────────────────────────
def test_quiz_seite_fragt_nur_rote_woerter(client):
    doc, ids = _doc({"green": 6, "redmid": 3})
    html = client.get(f"/doc/{doc}/quiz").text
    assert "Rote Wörter schnell klären" in html
    assert "redmid" in html and ">green<" not in html
    db.set_status(ids["redmid"], "known")
    assert "Nichts zu klären" in client.get(f"/doc/{doc}/quiz").text
