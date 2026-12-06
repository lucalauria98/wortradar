"""Seite „Mein Lexikon“."""
from __future__ import annotations

from fastapi import APIRouter, Form, Request, UploadFile
from fastapi.responses import PlainTextResponse, RedirectResponse

import lexikon

router = APIRouter()
templates = None
login_required = None


@router.get("/lexikon")
def page(request: Request, lang: str = "en", q: str = ""):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    lang = lang if lang in lexikon.LANGS else "en"
    return templates.TemplateResponse(request, "lexikon.html", {
        "request": request, "active": "lex", "lang": lang, "langs": lexikon.LANGS, "q": q,
        "words": lexikon.words(lang, q), "counts": lexikon.counts(),
        "flash": request.session.pop("flash", None)})


@router.post("/lexikon/text")
async def add(request: Request, lang: str = Form("en"), text: str = Form(""), file: UploadFile | None = None):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    source = "text"
    if file is not None and file.filename:
        text = (await file.read()).decode("utf-8", errors="replace")
        source = "datei"
    new, known = lexikon.add_text(text, lang, source)
    request.session["flash"] = {"text": f"{new} neue Wörter übernommen, {known} waren schon drin.", "kind": "ok"}
    return RedirectResponse(f"/lexikon?lang={lang}", status_code=303)


@router.post("/lexikon/entfernen")
def remove(request: Request, lang: str = Form(...), word: str = Form(...)):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    lexikon.remove(lang, word)
    return RedirectResponse(f"/lexikon?lang={lang}", status_code=303)


@router.get("/lexikon/export/{lang}.txt")
def export(request: Request, lang: str):
    if login_required(request) is None:
        return RedirectResponse("/login", status_code=303)
    return PlainTextResponse(lexikon.export_txt(lang),
                             headers={"Content-Disposition": f'attachment; filename="knownWords_{lang}.txt"'})
