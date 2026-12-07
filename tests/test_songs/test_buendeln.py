"""Phase 3: Songs-API und Worker bündeln Abfragen. Ergebnisse bleiben exakt gleich (Golden-Daten aus dem Stand
davor), nur die Zahl der Datenbank-Roundtrips sinkt und hängt nicht mehr von der Textlänge ab."""
import pytest
from fastapi.testclient import TestClient

from core import profiling
from songs import db, pipeline, srs, translate
from songs.api import app

from . import golden_build as golden
from .conftest import add_song
from .test_roles import fake_llm

client = TestClient(app)

SAETZE = [
    "il gatto dorme sul divano", "la luna brilla nella notte", "io canto una canzone",
    "tu vieni con me", "il mare è tranquillo", "noi andiamo a casa",
]


@pytest.fixture
def zaehler(monkeypatch):
    n = {"q": 0}
    monkeypatch.setattr(profiling, "count_query", lambda: n.__setitem__("q", n["q"] + 1))
    return n


def _fertig(playlist, monkeypatch, lyrics=golden.LYRICS, title="A") -> str:
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, title, lyrics)
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    return sid


# ── Ergebnis unverändert (Golden) ───────────────────────────────────────────
def test_build_und_translate_liefern_exakt_das_gleiche(playlist, monkeypatch):
    sid = _fertig(playlist, monkeypatch)
    c = db.connect()
    occ = [tuple(r) for r in c.execute(
        "SELECT l.idx, o.token_idx, o.surface, w.form, o.char_start, o.char_end, o.lemma, o.pos, o.morph, o.role, o.head_idx "
        "FROM occurrences o JOIN lines l ON l.id=o.line_id JOIN words w ON w.id=o.word_id ORDER BY l.idx, o.token_idx")]
    ot = [tuple(r) for r in c.execute(
        "SELECT l.idx, o.token_idx, ot.target_lang, ot.meaning, ot.lemma, ot.note, ot.phrase, ot.source "
        "FROM occurrence_translations ot JOIN occurrences o ON o.id=ot.occurrence_id JOIN lines l ON l.id=o.line_id "
        "ORDER BY l.idx, o.token_idx")]
    lt = [tuple(r) for r in c.execute(
        "SELECT l.idx, lt.target_lang, lt.text, lt.source FROM line_translations lt JOIN lines l ON l.id=lt.line_id ORDER BY l.idx")]
    cards = sorted(tuple(r) for r in c.execute("SELECT w.form, c.target_lang FROM cards c JOIN words w ON w.id=c.word_id"))
    words = sorted(tuple(r) for r in c.execute("SELECT lang, form FROM words"))
    assert occ == golden.OCC
    assert ot == golden.OT
    assert lt == golden.LT
    assert cards == golden.CARDS
    assert words == golden.WORDS
    assert [tuple(r) for r in c.execute("SELECT status, error, source_lang FROM songs WHERE id=?", (sid,))] == golden.ST
    assert [tuple(r) for r in c.execute(
        "SELECT target_lang, status FROM song_translations WHERE song_id=?", (sid,))] == golden.STT


def test_ids_sind_eindeutig_und_wiederholte_woerter_teilen_sich_ein_wort(playlist, monkeypatch):
    _fertig(playlist, monkeypatch)
    c = db.connect()
    assert c.execute("SELECT COUNT(*) FROM words").fetchone()[0] == len(golden.WORDS)
    assert c.execute("SELECT COUNT(DISTINCT id) FROM occurrences").fetchone()[0] == len(golden.OCC)
    assert c.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == len(golden.CARDS)


def test_get_song_antwortform(playlist, monkeypatch):
    sid = _fertig(playlist, monkeypatch, "la vedo\nla vedo\namore")
    card = db.connect().execute(
        "SELECT c.id FROM cards c JOIN words w ON w.id = c.word_id WHERE w.form = 'vedo'").fetchone()[0]
    state = srs.review(card, 3)["state"]
    d = client.get(f"/api/songs/{sid}").json()
    assert set(d) == {"song", "lines", "coverage", "progress", "target_lang", "playlists"}
    assert d["target_lang"] == "de"
    assert d["playlists"] == [{"id": playlist, "title": "Test", "target_lang": "de"}]
    assert d["song"]["status"] == "ready" and d["song"]["playlist_id"] == playlist
    assert d["coverage"] == {"tokens": 5, "mapped": 5, "missing": [], "complete": True}
    assert d["progress"] == srs.progress([sid], "de")
    assert [l["text"] for l in d["lines"]] == ["la vedo", "la vedo", "amore"]
    assert all(set(l) == {"id", "text", "lang", "translation", "words"} for l in d["lines"])
    assert [l["translation"] for l in d["lines"]] == ["x", "x", "x"]
    assert all(set(w) == {"id", "surface", "char_start", "char_end", "meaning", "state"}
               for l in d["lines"] for w in l["words"])
    assert [(w["surface"], w["meaning"], w["char_start"], w["char_end"]) for w in d["lines"][0]["words"]] \
        == [("la", "m:la", 0, 2), ("vedo", "m:vedo", 3, 7)]
    assert d["lines"][2]["words"][0]["state"] is None            # noch nicht gelernt
    assert d["lines"][0]["words"][1]["state"] == state           # "vedo" wurde bewertet (in beiden Zeilen)
    assert d["lines"][1]["words"][1]["state"] == state


def test_get_song_mit_tgt_ohne_uebersetzung(playlist, monkeypatch):
    sid = _fertig(playlist, monkeypatch, "la vedo")
    d = client.get(f"/api/songs/{sid}?tgt=en").json()
    assert d["target_lang"] == "en"
    assert d["lines"][0]["translation"] is None
    assert d["lines"][0]["words"][0]["meaning"] is None
    assert d["song"]["status"] == "translating"                  # in en gibt es noch keine fertige Übersetzung


def test_get_song_unbekannt_und_fremd(playlist, monkeypatch):
    assert client.get("/api/songs/gibt-es-nicht").status_code == 404


def test_coverage_erkennt_fehlende_woerter(playlist, monkeypatch):
    sid = _fertig(playlist, monkeypatch, "la vedo\namore")
    assert pipeline.coverage(sid) == {"tokens": 3, "mapped": 3, "missing": [], "complete": True}
    with db.tx() as c:
        c.execute("DELETE FROM occurrences WHERE surface = 'vedo'")
    cov = pipeline.coverage(sid)
    assert cov == {"tokens": 3, "mapped": 2, "missing": ["vedo"], "complete": False}


# ── Abfragezahl ─────────────────────────────────────────────────────────────
def _text(zeilen: int) -> str:
    return "\n".join(SAETZE[i % len(SAETZE)] for i in range(zeilen))


def test_get_song_abfragen_unabhaengig_von_der_zeilenzahl(playlist, monkeypatch, zaehler):
    kurz = _fertig(playlist, monkeypatch, _text(3), "Kurz")
    lang = _fertig(playlist, monkeypatch, _text(30), "Lang")
    zaehler["q"] = 0
    assert client.get(f"/api/songs/{kurz}").status_code == 200
    a = zaehler["q"]
    zaehler["q"] = 0
    assert client.get(f"/api/songs/{lang}").status_code == 200
    b = zaehler["q"]
    assert a == b <= 6, (a, b)


def test_coverage_eine_abfrage_pro_tabelle(playlist, monkeypatch, zaehler):
    sid = _fertig(playlist, monkeypatch, _text(20))
    zaehler["q"] = 0
    pipeline.coverage(sid)
    assert zaehler["q"] == 3                                     # Song, Zeilen, Vorkommen – nicht mehr je Zeile


def test_build_words_abfragen_unabhaengig_von_der_textlaenge(playlist, monkeypatch, zaehler):
    fake_llm(monkeypatch)
    kurz = add_song(playlist, 1, "Kurz", _text(4))
    lang = add_song(playlist, 2, "Lang", _text(40))
    zaehler["q"] = 0
    pipeline.build_words(kurz)
    a = zaehler["q"]
    zaehler["q"] = 0
    pipeline.build_words(lang)
    b = zaehler["q"]
    assert a <= 25 and b <= 25 and abs(a - b) <= 2, (a, b)


def test_translate_song_abfragen_pro_stapel_nicht_pro_wort(playlist, monkeypatch, zaehler):
    fake_llm(monkeypatch)
    a_id = add_song(playlist, 1, "A", _text(6))
    b_id = add_song(playlist, 2, "B", _text(12))               # beides ein Stapel (12 Zeilen je Aufruf)
    for sid in (a_id, b_id):
        pipeline.build_words(sid)
    zaehler["q"] = 0
    pipeline.translate_song(a_id)
    a = zaehler["q"]
    zaehler["q"] = 0
    pipeline.translate_song(b_id)
    b = zaehler["q"]
    assert a <= 20 and b <= 20 and abs(a - b) <= 2, (a, b)


# ── Robustheit ──────────────────────────────────────────────────────────────
def test_song_waehrend_der_uebersetzung_neu_erfasst(playlist, monkeypatch):
    """Werden die Zeilen mitten in der Übersetzung ersetzt (Text bearbeitet), darf nichts abstürzen und der Song
    bleibt zur erneuten Übersetzung vorgemerkt – er wird nicht fälschlich als fertig markiert."""
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "la vedo\namore")
    pipeline.build_words(sid)
    erster = {"ja": True}

    def words(items, tgt):
        if erster["ja"]:
            erster["ja"] = False
            pipeline.build_words(sid)                           # Zeilen und Vorkommen bekommen neue IDs
        return [[f"m:{t}" for t in it["tokens"]] for it in items]

    monkeypatch.setattr(translate, "translate_words", words)
    pipeline.translate_song(sid, "de")
    st = db.connect().execute("SELECT status FROM song_translations WHERE song_id = ? AND target_lang = 'de'",
                              (sid,)).fetchone()[0]
    assert st == "queued"
    pipeline.translate_song(sid, "de")                          # zweiter Durchlauf (der Worker macht das)
    st = db.connect().execute("SELECT status FROM song_translations WHERE song_id = ? AND target_lang = 'de'",
                              (sid,)).fetchone()[0]
    assert st == "done"
    assert db.connect().execute("SELECT COUNT(*) FROM occurrence_translations").fetchone()[0] == 3


def test_llm_available_wird_30_sekunden_gecacht(monkeypatch):
    calls = []
    monkeypatch.setattr(translate, "_llm_available_uncached", lambda: calls.append(1) or (True, "ok"))
    translate.llm_available_reset()
    assert translate.llm_available() == (True, "ok")
    assert translate.llm_available() == (True, "ok")
    assert len(calls) == 1
    translate._record_usage(0) if False else translate.llm_available_reset()
    translate.llm_available()
    assert len(calls) == 2
    jetzt = translate.time.monotonic()
    monkeypatch.setattr(translate.time, "monotonic", lambda: jetzt + translate._LLM_TTL + 1)
    translate.llm_available()
    assert len(calls) == 3
    translate.llm_available_reset()
