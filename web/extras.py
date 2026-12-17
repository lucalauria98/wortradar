"""Funktionen aus der früheren Streamlit-Oberfläche (app.py), jetzt im Web-Frontend:
Schnell-Quiz, Deck-Liste, Unlocks, Kontext-Übersetzung auf der Lernkarte, Einstellungen."""
from __future__ import annotations

import gzip

from fastapi import APIRouter, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from core import db, dictionary, ollama, srs
from core import vocab_model as vm
from core.coverage import GREEN_P, doc_stats_many, global_roi_words, quiz_candidates, unlock_words
from core.nlp import engine_name
from songs import db as songs_db
from songs import srs as songs_srs
from web import admin_routes

router = APIRouter()
templates = None          # wird von web/main.py gesetzt
login_required = None     # dto.
DOC_TYPES: dict = {}

STATUS_DE = {"unknown": "unbekannt", "learning": "im Lernen", "known": "bekannt",
             "ignored": "ignorieren", None: "ungetestet"}


def _go(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=303)


def _flash(request: Request, text: str, kind: str = "ok") -> None:
    request.session["flash"] = {"text": text, "kind": kind}


def _render(request: Request, name: str, ctx: dict):
    ctx = {"request": request, "flash": request.session.pop("flash", None), **ctx}
    return templates.TemplateResponse(request, name, ctx)


# ── Schnell-Quiz: unsichere Wörter mit Ja/Nein klären ───────────────────────
@router.get("/doc/{doc_id}/quiz")
def quiz(request: Request, doc_id: int):
    if login_required(request) is None:
        return _go("/login")
    doc = db.get_document(doc_id)
    if not doc:
        return _go("/")
    skipped = set(request.session.get(f"quiz_skip_{doc_id}", []))
    cands = [c for c in quiz_candidates(doc_id) if c["lemma_id"] not in skipped]
    item = cands[0] if cands else None
    ctx = db.lemma_first_context(item["lemma_id"], doc_id) if item else None
    return _render(request, "quiz.html", {"doc": doc, "item": item, "n": len(cands),
                                          "ctx": ctx["text"] if ctx else ""})


@router.post("/doc/{doc_id}/quiz")
def quiz_answer(request: Request, doc_id: int, lemma_id: int = Form(...), answer: str = Form(...)):
    if login_required(request) is None:
        return _go("/login")
    if answer == "skip":
        key = f"quiz_skip_{doc_id}"
        request.session[key] = (request.session.get(key, []) + [lemma_id])[-200:]
    else:
        db.set_status(lemma_id, "known" if answer == "yes" else "unknown")
    return _go(f"/doc/{doc_id}/quiz")


# ── Deck-Liste: Übersetzung und Status direkt bearbeiten ────────────────────
def deck_rows(doc_id: int, include_unsure: bool) -> list[dict]:
    params = vm.load_model()
    rows, seen = [], set()
    for r in db.doc_lemma_summary(doc_id):
        p = vm.effective_p(r["status"], r["zipf"] or 0.0, params)
        in_deck = r["status"] in ("unknown", "learning") or (
            include_unsure and r["status"] is None and p < GREEN_P)
        if in_deck:
            seen.add(r["lemma_id"])
            rows.append({**dict(r), "status_de": STATUS_DE[r["status"]]})
    for r in db.doc_marked_function_lemmas(doc_id):
        if r["lemma_id"] not in seen:
            seen.add(r["lemma_id"])
            rows.append({**dict(r), "status_de": STATUS_DE[r["status"]]})
    return rows


@router.get("/doc/{doc_id}/deck")
def deck(request: Request, doc_id: int, unsure: int = 1):
    if login_required(request) is None:
        return _go("/login")
    doc = db.get_document(doc_id)
    if not doc:
        return _go("/")
    rows = deck_rows(doc_id, bool(unsure))
    return _render(request, "deck.html", {
        "doc": doc, "rows": rows, "unsure": unsure, "statuses": STATUS_DE,
        "ai_on": dictionary.get_ai_config()["provider"] is not None,
        "n_new": sum(1 for r in rows if r["status"] is None)})


@router.post("/doc/{doc_id}/deck/save")
async def deck_save(request: Request, doc_id: int):
    if login_required(request) is None:
        return _go("/login")
    form = await request.form()
    words, changed_tr, n_st = {}, {}, 0
    for key, val in form.items():
        if key.startswith("w_"):
            words[key[2:]] = val
    for lid, word in words.items():
        tr_new, tr_old = form.get(f"tr_{lid}", ""), form.get(f"tro_{lid}", "")
        if tr_new.strip() != tr_old.strip() and tr_new.strip():
            changed_tr[word] = tr_new.strip()
        st_new, st_old = form.get(f"st_{lid}", ""), form.get(f"sto_{lid}", "")
        if st_new != st_old:
            db.set_status(int(lid), st_new or None)
            n_st += 1
    if changed_tr:
        db.dict_store(changed_tr, "manuell")
    _flash(request, f"Gespeichert: {len(changed_tr)} Übersetzungen, {n_st} Status.")
    return _go(f"/doc/{doc_id}/deck")


def _contexts(rows, doc_id):
    out = []
    for r in rows:
        c = db.lemma_first_context(r["lemma_id"], doc_id)
        out.append((r["lemma"], c["text"] if c else ""))
    return out


@router.post("/doc/{doc_id}/deck/fill")
def deck_fill(request: Request, doc_id: int):
    """Nur LEERE Felder: Offline-Wörterbuch, dann KI im Kontext, sonst MyMemory."""
    if login_required(request) is None:
        return _go("/login")
    rows = deck_rows(doc_id, True)
    need = [{"lemma": r["lemma"], "translation": r["translation"] or ""} for r in rows]
    ctx = dict(_contexts([r for r in rows if not r["translation"]], doc_id))
    res = dictionary.translate_missing(need, ctx)
    parts = [f"{res['offline']}× Wörterbuch"] if res.get("offline") else []
    if res.get("ai"):
        parts.append(f"{res['ai']}× KI im Kontext")
    if res.get("mymemory"):
        parts.append(f"{res['mymemory']}× MyMemory")
    text = (f"{res['total_new']} Übersetzungen ergänzt ({', '.join(parts)})."
            if res.get("total_new") else "Keine neuen Übersetzungen.")
    if res.get("error"):
        text += " " + res["error"]
    elif res.get("missing"):
        text += f" {res['missing']} Wörter ohne Treffer (meist Eigennamen)."
    _flash(request, text, "warn" if res.get("error") else "ok")
    return _go(f"/doc/{doc_id}/deck")


@router.post("/doc/{doc_id}/deck/ai")
def deck_ai(request: Request, doc_id: int):
    """Ganzes Deck per KI im Kontext neu übersetzen (korrigiert auch Wörterbuch-Treffer)."""
    if login_required(request) is None:
        return _go("/login")
    n, err = dictionary.ai_retranslate(_contexts(deck_rows(doc_id, True), doc_id))
    _flash(request, err or f"{n} Wörter im Kontext neu übersetzt.", "warn" if err else "ok")
    return _go(f"/doc/{doc_id}/deck")


@router.post("/doc/{doc_id}/deck/all")
def deck_all(request: Request, doc_id: int):
    if login_required(request) is None:
        return _go("/login")
    ids = [r["lemma_id"] for r in deck_rows(doc_id, True) if r["status"] is None]
    if ids:
        db.set_status_bulk(ids, "unknown")
    _flash(request, f"{len(ids)} Wörter ins Lern-Deck aufgenommen.")
    return _go(f"/doc/{doc_id}/deck")


# ── Unlocks: mit den wenigsten Vokabeln die meisten Dokumente freischalten ──
@router.get("/unlocks")
def unlocks(request: Request):
    if login_required(request) is None:
        return _go("/login")
    rows = db.list_documents()
    stats = doc_stats_many([d["id"] for d in rows])
    ranked = sorted(((d, stats[d["id"]]) for d in rows),
                    key=lambda x: (x[1].words_to_98, -x[1].coverage))
    docs = [{"doc": d, "s": s, "icon": DOC_TYPES.get(d["doc_type"], "📄"),
             "words": unlock_words(d["id"]) if s.words_to_98 else []} for d, s in ranked]
    return _render(request, "unlocks.html", {"docs": docs, "roi": global_roi_words(20),
                                             "calibrated": vm.is_calibrated()})


@router.post("/unlocks/{doc_id}/learn")
def unlocks_learn(request: Request, doc_id: int):
    if login_required(request) is None:
        return _go("/login")
    ids = [w["lemma_id"] for w in unlock_words(doc_id)]
    srs.start_learning(ids)
    _flash(request, f"{len(ids)} Wörter ins Lernen aufgenommen.")
    return _go("/unlocks")


@router.post("/unlocks/roi")
def unlocks_roi(request: Request):
    if login_required(request) is None:
        return _go("/login")
    srs.start_learning([r["lemma_id"] for r in global_roi_words(20)[:10]])
    _flash(request, "Top 10 ins Lernen aufgenommen.")
    return _go("/unlocks")


# ── Lernkarte: im Kontext übersetzen oder selbst korrigieren ────────────────
@router.post("/learn/context")
def learn_context(request: Request, lemma: str = Form(...), ctx: str = Form(""), doc_id: str = Form("")):
    if login_required(request) is None:
        return _go("/login")
    back = f"/learn?doc_id={doc_id}&show=1" if doc_id else "/learn?show=1"
    if not dictionary.get_ai_config()["provider"]:
        _flash(request, "Dafür zuerst unter Einstellungen einen KI-Anbieter eintragen.", "warn")
        return _go(back)
    try:
        new = dictionary.context_translate(lemma, ctx)
    except dictionary.AITranslationError as e:
        _flash(request, str(e), "warn")
        return _go(back)
    if new:
        db.dict_store({lemma: new}, "manuell")
        _flash(request, f"„{lemma}“ → {new}")
    else:
        _flash(request, "Keine Übersetzung erhalten – später nochmal.", "warn")
    return _go(back)


@router.post("/learn/translation")
def learn_translation(request: Request, lemma: str = Form(...), de: str = Form(""), doc_id: str = Form("")):
    if login_required(request) is None:
        return _go("/login")
    if de.strip():
        db.dict_store({lemma: de.strip()}, "manuell")
    return _go(f"/learn?doc_id={doc_id}&show=1" if doc_id else "/learn?show=1")


# ── Statistik (Motivation; Streak folgt später) ─────────────────────────────
@router.get("/statistik")
def statistik(request: Request):
    if login_required(request) is None:
        return _go("/login")
    kc = db.knowledge_counts()
    pl_ids = [r[0] for r in songs_db.connect().execute("SELECT id FROM playlists")]
    songs_total = {"cards": 0, "new": 0, "learning": 0, "known": 0, "due": 0}
    for p in songs_srs.progress_many(pl_ids).values():
        for k in songs_total:
            songs_total[k] += p.get(k, 0)
    return _render(request, "statistik.html", {
        "known": kc.get("known", 0), "learning": kc.get("learning", 0),
        "calibrated": vm.is_calibrated(),
        "vocab": vm.estimate_vocab_size() if vm.is_calibrated() else None,
        "songs": songs_total,
    })


# ── Einstellungen ───────────────────────────────────────────────────────────
@router.get("/einstellungen")
def settings(request: Request):
    user = login_required(request)
    if user is None:
        return _go("/login")
    own = db.meta_get_many(["ai_provider", "ai_url", "ai_model", "ai_key"])
    return _render(request, "settings.html", {
        "user": user, "cfg": dictionary.get_ai_config(), "providers": dictionary.PROVIDERS,
        "own": {k: own[k] or "" for k in ("ai_provider", "ai_url", "ai_model")},
        "has_key": bool(own["ai_key"]), "dict_size": db.dict_size(), "engine": engine_name(),
        "calibrated": vm.is_calibrated(), "is_admin": admin_routes.is_admin(user),
        "vocab": vm.estimate_vocab_size() if vm.is_calibrated() else None})


@router.post("/einstellungen/ki")
def settings_ai(request: Request, provider: str = Form(""), url: str = Form(""),
                model: str = Form(""), key: str = Form("")):
    if login_required(request) is None:
        return _go("/login")
    if provider and provider not in dictionary.PROVIDERS:
        provider = ""
    db.meta_set("ai_provider", provider)
    db.meta_set("ai_url", url.strip())
    db.meta_set("ai_model", model.strip())
    if key.strip():
        db.meta_set("ai_key", key.strip())
    if not provider:
        db.meta_set("ai_key", "")
    _flash(request, "KI-Einstellung gespeichert." if provider else "Eigene Einstellung entfernt – Server-Vorgabe gilt.")
    return _go("/einstellungen")


@router.get("/einstellungen/ollama-modelle")
def settings_ollama_models(request: Request, url: str = ""):
    """Installierte Ollama-Modelle als JSON (die Einstellungsseite lädt sie nachträglich, damit sie nie wartet)."""
    from fastapi.responses import JSONResponse  # noqa: PLC0415

    if login_required(request) is None:
        return JSONResponse({"ok": False, "error": "login", "models": []}, status_code=401)
    if not dictionary.custom_ai_allowed():
        return JSONResponse({"ok": False, "error": "Online gesperrt (Schutz des Servers)", "models": []})
    if url and not ollama.valid_url(url):
        return JSONResponse({"ok": False, "error": "Ungültige Adresse", "models": []})
    res = dict(ollama.list_models(url or None))
    alle = res["models"]
    res["models"] = [m for m in alle if m.get("chat", True)]     # Einbettungs-/OCR-Modelle übersetzen nicht
    res["hidden"] = len(alle) - len(res["models"])
    return JSONResponse(res)


@router.post("/einstellungen/ki/test")
def settings_ai_test(request: Request):
    if login_required(request) is None:
        return _go("/login")
    try:
        got = dictionary.ai_translate([("lane", "Driving at 90 down those country lanes")])
        _flash(request, f"Funktioniert: „lane“ → {got.get('lane', '(leer)')}" if got
               else "Keine KI konfiguriert.", "ok" if got else "warn")
    except dictionary.AITranslationError as e:
        _flash(request, str(e), "warn")
    except Exception as e:  # noqa: BLE001
        _flash(request, f"Fehler: {e}", "warn")
    return _go("/einstellungen")


@router.post("/einstellungen/woerterbuch/download")
def settings_dict_download(request: Request):
    if login_required(request) is None:
        return _go("/login")
    try:
        n = dictionary.download_and_import_ding()
        _flash(request, f"{n:,} Einträge importiert.".replace(",", "."))
    except Exception as e:  # noqa: BLE001
        _flash(request, f"Download fehlgeschlagen: {e}", "warn")
    return _go("/einstellungen")


@router.post("/einstellungen/woerterbuch/upload")
async def settings_dict_upload(request: Request, file: UploadFile):
    if login_required(request) is None:
        return _go("/login")
    raw = await file.read()
    if (file.filename or "").endswith(".gz") or raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    n = dictionary.import_dictionary_file(raw.decode("utf-8", errors="replace"))
    _flash(request, f"{n:,} Einträge importiert.".replace(",", "."))
    return _go("/einstellungen")


@router.post("/einstellungen/kalibrierung-loeschen")
def settings_reset_calibration(request: Request):
    if login_required(request) is None:
        return _go("/login")
    vm.save_model(None)
    _flash(request, "Kalibrierung entfernt – Wortschatztest einfach neu machen.")
    return _go("/einstellungen")


@router.post("/einstellungen/alles-loeschen")
def settings_delete_mine(request: Request, confirm: str = Form("")):
    """Löscht NUR die eigenen Daten (Texte, Lernstand, Test, Einstellungen, Song-Sammlungen).
    Das gemeinsame Wörterbuch und der Song-Katalog bleiben für die anderen Nutzer."""
    if login_required(request) is None:
        return _go("/login")
    if confirm != "LÖSCHEN":
        _flash(request, "Zum Bestätigen LÖSCHEN eintippen.", "warn")
        return _go("/einstellungen")
    db.delete_all_user_data()
    vm.forget_model_cache()
    from songs import db as songs_db  # noqa: PLC0415
    with songs_db.tx() as c:
        for t in ("reviews", "card_states", "playlists", "settings"):
            c.execute(f"DELETE FROM {t}")           # RLS: nur eigene Zeilen
    request.session.pop("test", None)
    _flash(request, "Deine Daten wurden gelöscht.")
    return _go("/")
