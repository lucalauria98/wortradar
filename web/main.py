"""WortRadar – eine App für Texte, Songs und das eigene Lexikon (FastAPI).

- Texte (ehemals wortradar): Jinja-Seiten hier und in web/extras.py
- Songs (ehemals SONGS2ANKI): JSON-API + Oberfläche, eingehängt unter /songs
- Mein Lexikon (ehemals personalLexikon): web/lexikon_routes.py
Logik liegt in core/, songs/, lexikon/; hier nur die HTTP-Schicht.
Login über core.auth (Supabase), Nutzertrennung pro Request (core.pg).

Start lokal:
    uvicorn web.main:app --reload --port 8000
"""
from __future__ import annotations

import os
import secrets
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

# ── Konfiguration: Umgebung bzw. lokale .env ─────────────────────────────────
# Auf dem Server liegen SUPABASE_*, DATABASE_URL, GROQ_API_KEY etc. in der
# Umgebung. Ohne SUPABASE_URL/ANON_KEY läuft die App ohne Login (Nutzer "local").

from songs import config as _config  # noqa: E402

_config.load_env()          # .env im Projektordner (lokal); echte Umgebungsvariablen gewinnen

from core import auth, db, dictionary, profiling, srs  # noqa: E402
from core import vocab_model as vm  # noqa: E402
from core.coverage import doc_analysis, doc_stats_many, is_green, unlock_words  # noqa: E402
from core.importers import parse_pasted, parse_upload  # noqa: E402
from core.pipeline import ingest_document  # noqa: E402
from songs import pipeline as songs_pipeline  # noqa: E402
from songs.library import library_songs  # noqa: E402
from songs.api import app as songs_app  # noqa: E402

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))
# Template-Cache aus: umgeht einen Jinja2-LRUCache-Bug unter Python 3.14
# ("unhashable type"). Neu-Laden kostet bei unserer Größe nichts Messbares.
templates.env.cache = None

def _warmup() -> None:
    """spaCy-Modell vorab laden (dauert ~0,7 s) – sonst wartet der erste Import bzw. die erste Einstellungsseite."""
    try:
        from core.nlp import get_engine  # noqa: PLC0415

        get_engine()
    except Exception:  # noqa: BLE001 – Vorwärmen ist nur eine Beschleunigung
        pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()            # Migrationen aus supabase/migrations (idempotent)
    threading.Thread(target=_warmup, daemon=True, name="warmup").start()   # erste Seite nicht mit dem Modell-Laden belasten
    if os.environ.get("WORTRADAR_WORKER", "1") != "0":
        songs_pipeline.start()  # Hintergrund: Song-Import, Lyrics, Übersetzung
    yield


app = FastAPI(title="WortRadar", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SESSION_SECRET") or secrets.token_hex(32),
    https_only=False,          # Render/Cloud Run terminieren TLS am Proxy
    same_site="lax",
)
if profiling.ENABLED:
    # Nur mit WR_PROFILE=1: pro Anfrage eine Zeile "[profil] GET / 312 ms · 5 Abfragen · 0 neue Verbindungen"
    import time as _time  # noqa: E402

    @app.middleware("http")
    async def _profil(request: Request, call_next):
        counter = profiling.begin()
        t0 = _time.perf_counter()
        response = await call_next(request)
        if not request.url.path.startswith("/static"):
            ms = (_time.perf_counter() - t0) * 1000
            print(f"[profil] {request.method} {request.url.path} {response.status_code} · {ms:.0f} ms · "
                  f"{profiling.summary(counter)}", flush=True)
        return response

app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")
# Songs (ehemals SONGS2ANKI): eigene JSON-API + Oberfläche unter /songs, gleicher Login
app.mount("/songs", songs_app, name="songs")


# ── Hilfen ───────────────────────────────────────────────────────────────────
DOC_TYPES = {"song": "🎵", "buch": "📖", "blog": "📝", "film": "🎬", "text": "📄"}
AMPEL = {"gruen": "#3ddc84", "gelb": "#ffb454", "rot": "#ff5d5d"}


def current_user(request: Request) -> dict | None:
    """Liest den eingeloggten Nutzer aus der Session und setzt die DB-user_id.
    Im Dev-Modus (Supabase nicht konfiguriert) ist niemand eingeloggt nötig."""
    user = request.session.get("user")
    db.set_current_user(user["id"] if user else None)
    return user


def login_required(request: Request) -> dict | None:
    """Gibt den Nutzer zurück, oder None wenn ein Redirect nötig ist.
    Wenn Supabase nicht konfiguriert ist, läuft die App ohne Login (Dev)."""
    user = current_user(request)
    if auth.is_configured() and not user:
        return None
    return user or {"id": "local", "email": "lokal"}


def word_known(tok: dict) -> bool:
    """Binär grün/rot – die eine Regel steht in core.coverage.is_green."""
    return is_green(tok["status"], tok["p"])


def coverage_label(c: float) -> str:
    if c >= 0.98:
        return "🟢 komfortabel"
    if c >= 0.95:
        return "🟡 machbar"
    return "🔴 anstrengend"


def render_doc_lines(doc_id: int) -> tuple[list[dict], object]:
    """Bereitet Zeilen fürs Template auf: jedes Token mit Farbe & lemma_id."""
    lines, stats = doc_analysis(doc_id)
    translations = {}
    lemmas = [t["lemma"] for lv in lines for t in lv.tokens if t.get("lemma")]
    if lemmas:
        translations = db.dict_lookup(list(set(lemmas)))
    out = []
    for lv in lines:
        segs, cur = [], 0
        for t in sorted(lv.tokens, key=lambda x: x["c0"]):
            if t["c0"] > cur:
                segs.append({"plain": lv.text[cur:t["c0"]]})
            de = translations.get(t.get("lemma") or "")
            segs.append({
                "surface": t["surface"],
                "lid": t.get("lemma_id"),
                "known": word_known(t),
                "tip": (t.get("lemma") or "") + (f" → {de}" if de else ""),
            })
            cur = t["c1"]
        if cur < len(lv.text):
            segs.append({"plain": lv.text[cur:]})
        out.append({"segs": segs, "color": AMPEL.get(lv.ampel, "#888"),
                    "t_start": lv.t_start})
    return out, stats


# ── Auth-Routen ──────────────────────────────────────────────────────────────
@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if current_user(request):
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(request, "login.html", {
        "request": request, "configured": auth.is_configured(), "error": None})


@app.post("/login", response_class=HTMLResponse)
def login_submit(request: Request, email: str = Form(...), password: str = Form(...)):
    try:
        user = auth.sign_in(email, password)
        request.session["user"] = {"id": user["id"], "email": user["email"]}
        return RedirectResponse("/", status_code=303)
    except Exception as e:  # noqa: BLE001
        return templates.TemplateResponse(request, "login.html", {
            "request": request, "configured": True,
            "error": auth.friendly_error(e)}, status_code=400)


@app.post("/register", response_class=HTMLResponse)
def register_submit(request: Request, email: str = Form(...), password: str = Form(...)):
    try:
        res = auth.sign_up(email, password)
        if res.get("needs_confirm"):
            return templates.TemplateResponse(request, "login.html", {
                "request": request, "configured": True, "error": None,
                "info": "Fast fertig! Bestätige deine E-Mail, dann anmelden."})
        if res.get("id"):
            request.session["user"] = {"id": res["id"], "email": res["email"]}
            return RedirectResponse("/", status_code=303)
    except Exception as e:  # noqa: BLE001
        return templates.TemplateResponse(request, "login.html", {
            "request": request, "configured": True,
            "error": auth.friendly_error(e)}, status_code=400)
    return RedirectResponse("/login", status_code=303)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


# ── Bibliothek (Startseite) ──────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def library(request: Request):
    user = login_required(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    docs = []
    rows = db.list_documents()
    stats = doc_stats_many([d["id"] for d in rows])
    for d in rows:
        s = stats[d["id"]]
        docs.append({
            "id": d["id"], "title": d["title"], "artist": d["artist"],
            "icon": DOC_TYPES.get(d["doc_type"], "📄"),
            "coverage": s.coverage, "label": coverage_label(s.coverage),
            "words_to_98": s.words_to_98,
        })
    test = request.session.get("test")
    test_paused = bool(test) and "seed" in test
    return templates.TemplateResponse(request, "library.html", {
        "request": request, "user": user, "docs": docs, "songs": library_songs(),
        "calibrated": vm.is_calibrated(),
        "vocab": vm.estimate_vocab_size() if vm.is_calibrated() else None,
        "test_paused": test_paused,
        "test_i": test["i"] if test_paused else None,
        "test_n": len(vm.make_test_items(seed=test["seed"])) if test_paused else None,
    })


# ── Import ───────────────────────────────────────────────────────────────────
@app.get("/import", response_class=HTMLResponse)
def import_page(request: Request):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "import.html", {"request": request})


@app.post("/import")
async def import_submit(request: Request, title: str = Form(""),
                        doc_type: str = Form("text"), text: str = Form(""),
                        artist: str = Form(""), file: UploadFile | None = None):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    if file is not None and file.filename:
        data = await file.read()
        lines = parse_upload(file.filename, data)
        title = title or Path(file.filename).stem
    else:
        lines = parse_pasted(text)
        title = title or "Ohne Titel"
    if not lines:
        return templates.TemplateResponse(request, "import.html", {
            "request": request, "error": "Kein Text erkannt."}, status_code=400)
    doc_id = ingest_document(title, doc_type, lines, artist)
    return RedirectResponse(f"/doc/{doc_id}", status_code=303)


# ── Dokument-Ansicht ─────────────────────────────────────────────────────────
@app.get("/doc/{doc_id}", response_class=HTMLResponse)
def document(request: Request, doc_id: int):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    doc = db.get_document(doc_id)
    if not doc:
        return RedirectResponse("/", status_code=303)
    lines, stats = render_doc_lines(doc_id)
    return templates.TemplateResponse(request, "document.html", {
        "request": request, "doc": doc, "lines": lines, "stats": stats,
        "label": coverage_label(stats.coverage),
        "icon": DOC_TYPES.get(doc["doc_type"], "📄"),
    })


@app.post("/word/{lemma_id}/toggle")
async def toggle_word(request: Request, lemma_id: int):
    """Setzt den vom Client gewünschten Zustand: {"known": true} -> bekannt, false -> unbekannt (ins Deck).

    Der Client färbt dabei ALLE Vorkommen des Wortes um, deshalb schickt er den gewünschten Zustand und nicht
    „was er gerade sieht“. Alt: {"was_known": …} dreht um (nur noch als Rückfallebene)."""
    login_required(request)
    body = await request.json()
    known = bool(body["known"]) if "known" in body else not bool(body.get("was_known"))
    db.set_status(lemma_id, "known" if known else "unknown")
    return JSONResponse({"known": known})


@app.post("/words/unknown")
async def mark_unknown(request: Request):
    """Markierte Passage: alle enthaltenen Wörter als „kenne ich nicht“ (ins Lern-Deck)."""
    if login_required(request) is None:
        return JSONResponse({"error": "login"}, status_code=401)
    body = await request.json()
    ids = [int(i) for i in body.get("lemma_ids", [])][:500]
    if ids:
        db.set_status_bulk(ids, "unknown")
    return JSONResponse({"marked": len(ids)})


@app.post("/doc/{doc_id}/meta")
def edit_doc_meta(request: Request, doc_id: int, title: str = Form(""), artist: str = Form("")):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    db.update_document_meta(doc_id, title, artist)
    return RedirectResponse(f"/doc/{doc_id}", status_code=303)


@app.post("/doc/{doc_id}/delete")
def delete_doc(request: Request, doc_id: int):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    db.delete_document(doc_id)
    return RedirectResponse("/", status_code=303)


# ── Wortschatztest (3 Level: 15 / 20 / Rest) ────────────────────────────────
def _test_answers(session: str) -> list[dict]:
    """Antworten aus der DB, mit dem "Genau"-Modus verrechnet: eine "Kenne ich"-
    Antwort, deren Bedeutung falsch bestätigt wurde, zählt wie geraten (False)."""
    out = []
    for r in db.get_test_answers(session):
        answer = bool(r["answer"])
        if answer and r["confirmed"] == 0:
            answer = False
        out.append({"zipf": r["zipf"], "pseudo": bool(r["pseudo"]), "answer": answer})
    return out


def _finish_test(request: Request, test: dict) -> HTMLResponse:
    params = vm.fit_curve(_test_answers(test["session"]))
    vm.save_model(params)
    n_reset = vm.reconcile_status_after_calibration(params)
    request.session["test"] = None
    return templates.TemplateResponse(request, "test_done.html", {
        "p": params, "vocab": vm.estimate_vocab_size(params), "n_reset": n_reset})


@app.get("/test", response_class=HTMLResponse)
def test_page(request: Request):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    test = request.session.get("test")
    # "seed" fehlt = alter/kaputter Cookie-State (frühere Version) -> verwerfen,
    # damit niemand mit einem hängenden Test feststeckt.
    if not test or "seed" not in test:
        request.session["test"] = None
        return templates.TemplateResponse(request, "test_start.html", {
            "calibrated": vm.is_calibrated(),
            "vocab": vm.estimate_vocab_size() if vm.is_calibrated() else None})
    # Items deterministisch aus dem Seed reproduzieren (nicht im Cookie halten!).
    items = vm.make_test_items(seed=test["seed"])
    i = test["i"]
    level = test.get("level", 1)
    pending = test.get("pending")
    if pending:
        return templates.TemplateResponse(request, "test_confirm.html", {
            "pending": pending, "i": i, "n": len(items)})
    lo, hi = vm.level_bounds(level, len(items))
    if i < len(items) and i >= hi:
        # Level fertig, aber noch nicht der ganze Test – Zwischenstand zeigen.
        params = vm.fit_curve(_test_answers(test["session"]))
        vm.save_model(params)
        vm.reconcile_status_after_calibration(params)
        return templates.TemplateResponse(request, "test_level_done.html", {
            "level": level, "n_levels": vm.N_LEVELS, "p": params,
            "vocab": vm.estimate_vocab_size(params), "i": i, "n": len(items)})
    if i < len(items):
        return templates.TemplateResponse(request, "test_item.html", {
            "item": items[i], "i": i, "n": len(items),
            "level": level, "n_levels": vm.N_LEVELS})
    # ganzer Test fertig -> auswerten. Antworten kommen aus der DB, nicht aus dem Cookie.
    return _finish_test(request, test)


@app.post("/test/start")
def test_start(request: Request):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    # NUR Seed + Position im Cookie (winzig). Die Testwörter werden daraus
    # reproduziert, die Antworten landen in der DB-Tabelle test_answers.
    # Verhindert das 4-KB-Cookie-Limit, an dem der Test vorher einfror.
    request.session["test"] = {
        "seed": secrets.randbelow(2**31), "i": 0, "level": 1,
        "session": str(uuid.uuid4())}
    return RedirectResponse("/test", status_code=303)


@app.post("/test/continue")
def test_continue(request: Request):
    """Weiter ins nächste Level (nach einem Zwischenstand)."""
    test = request.session.get("test")
    if test and "seed" in test:
        test["level"] = min(test.get("level", 1) + 1, vm.N_LEVELS)
        request.session["test"] = test
    return RedirectResponse("/test", status_code=303)


@app.post("/test/finish")
def test_finish(request: Request):
    """Jetzt aufhören (z. B. nach Level 1) – das bisherige Modell bleibt gespeichert."""
    test = request.session.get("test")
    if not test or "seed" not in test:
        return RedirectResponse("/test", status_code=303)
    login_required(request)
    return _finish_test(request, test)


@app.post("/test/cancel")
def test_cancel(request: Request):
    request.session["test"] = None
    return RedirectResponse("/test", status_code=303)


@app.post("/test/answer")
def test_answer(request: Request, known: str = Form(...)):
    test = request.session.get("test")
    if not test or "seed" not in test:
        request.session["test"] = None
        return RedirectResponse("/test", status_code=303)
    login_required(request)
    items = vm.make_test_items(seed=test["seed"])
    i = test["i"]
    if i >= len(items):
        return RedirectResponse("/test", status_code=303)
    it = items[i]
    if known == "1" and not it["pseudo"]:
        de = db.dict_lookup([it["word"]]).get(it["word"])
        options = vm.mc_options(it["word"], it["zipf"], de, seed=test["seed"] + i) if de else None
        if options:
            test["pending"] = {"idx": i, "word": it["word"], "zipf": it["zipf"],
                               "correct": de, "options": options}
            request.session["test"] = test
            return RedirectResponse("/test", status_code=303)
    db.save_test_answer(test["session"], it["word"], it["zipf"],
                        it["pseudo"], known == "1")
    test["i"] = i + 1
    request.session["test"] = test
    return RedirectResponse("/test", status_code=303)


@app.post("/test/confirm")
def test_confirm(request: Request, picked: str = Form(...)):
    """Antwort auf die "Genau"-Multiple-Choice-Frage nach einem "Kenne ich"."""
    test = request.session.get("test")
    pending = test.get("pending") if test else None
    if not test or not pending:
        return RedirectResponse("/test", status_code=303)
    login_required(request)
    confirmed = picked == pending["correct"]
    db.save_test_answer(test["session"], pending["word"], pending["zipf"],
                        False, True, confirmed=confirmed)
    test["i"] = pending["idx"] + 1
    test.pop("pending", None)
    request.session["test"] = test
    return RedirectResponse("/test", status_code=303)


# ── Heute lernen (Flip-Karten, FSRS) ─────────────────────────────────────────
import re as _re

from fsrs import Rating  # noqa: E402

_RATINGS = {1: Rating.Again, 2: Rating.Hard, 3: Rating.Good, 4: Rating.Easy}


@app.get("/learn", response_class=HTMLResponse)
def learn(request: Request, doc_id: int | None = None, show: int = 0):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    cards = db.due_cards(doc_id)
    if not cards:
        return templates.TemplateResponse(request, "learn_done.html", {
            "request": request})
    card = cards[0]
    ctx = db.lemma_first_context(card["lemma_id"], doc_id)
    ctx_text = ctx["text"] if ctx else ""
    cloze = (_re.sub(_re.escape(ctx["surface"]), "_____", ctx_text,
                     flags=_re.IGNORECASE) if ctx else "")
    return templates.TemplateResponse(request, "learn.html", {
        "request": request, "card": card, "n": len(cards), "doc_id": doc_id, "show": show,
        "flash": request.session.pop("flash", None),
        "ctx_text": ctx_text, "cloze": cloze,
        "translation": card["translation"] or "(noch keine Übersetzung)",
    })


@app.post("/learn/rate")
def learn_rate(request: Request, lemma_id: int = Form(...),
               fsrs: str = Form(""), rating: int = Form(...), doc_id: str = Form("")):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    res = srs.review(lemma_id, fsrs or None, _RATINGS.get(rating, Rating.Good))
    if res.get("graduated"):
        request.session["flash"] = {"text": "Wort sitzt – als bekannt markiert! 🏆", "kind": "ok"}
    return RedirectResponse(f"/learn?doc_id={doc_id}" if doc_id.isdigit() else "/learn", status_code=303)


# ── Funktionen der früheren Streamlit-Oberfläche ────────────────────────────
from web import extras  # noqa: E402

extras.templates = templates
extras.login_required = login_required
extras.DOC_TYPES = DOC_TYPES
app.include_router(extras.router)

from web import lexikon_routes  # noqa: E402

lexikon_routes.templates = templates
lexikon_routes.login_required = login_required
app.include_router(lexikon_routes.router)

from web import admin_routes  # noqa: E402

admin_routes.templates = templates
admin_routes.login_required = login_required
app.include_router(admin_routes.router)


@app.get("/health")
def health():
    return {"ok": True}
