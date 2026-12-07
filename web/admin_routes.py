"""Admin-Seite: welches Modell übersetzt Songs, Modelle ausprobieren."""
from __future__ import annotations

import os

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from core import auth
from songs import translate

router = APIRouter()
templates = None
login_required = None


def admin_emails() -> set[str]:
    return {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}


def is_admin(user: dict | None) -> bool:
    """Lokal ohne Login: ja. Mit Login: nur E-Mails aus ADMIN_EMAILS."""
    if user is None:
        return False
    if not auth.is_configured():
        return True
    return (user.get("email") or "").lower() in admin_emails()


def _guard(request: Request):
    """(user, Redirect): Redirect, wenn nicht eingeloggt oder kein Admin."""
    user = login_required(request)
    if user is None:
        return None, RedirectResponse("/login", status_code=303)
    if not is_admin(user):
        return None, RedirectResponse("/", status_code=303)
    return user, None


def _page(request: Request, result: dict | None = None):
    models = {}
    for kind in ("words", "lines"):
        current = translate.model_for(kind)
        models[kind] = {"current": current, "default": translate.MODEL_FOR[kind],
                        "custom": current != translate.MODEL_FOR[kind]}
    usage = [{"model": m, "tokens": translate.usage_today(m)[1], "requests": translate.usage_today(m)[0]}
             for m in translate.active_models()]
    return templates.TemplateResponse(request, "admin.html", {
        "request": request, "active": "settings", "flash": request.session.pop("flash", None),
        "models": models, "usage": usage, "daily_tokens": translate.DAILY_TOKENS,
        "groq": translate.PROVIDER == "groq", "available": translate.groq_models(), "result": result})


@router.get("/admin")
def admin(request: Request):
    _, redirect = _guard(request)
    return redirect or _page(request)


@router.post("/admin/modelle")
def save_models(request: Request, words: str = Form(""), lines: str = Form(""), reset: str = Form("")):
    _, redirect = _guard(request)
    if redirect:
        return redirect
    if reset:
        translate.set_model("words", None)
        translate.set_model("lines", None)
        request.session["flash"] = {"text": "Standardmodelle gelten wieder.", "kind": "ok"}
        return RedirectResponse("/admin", status_code=303)
    words, lines = words.strip(), lines.strip()
    bad = [v for v in (words, lines) if v and not translate.valid_model_name(v)]
    if bad:
        request.session["flash"] = {"text": "Ungültiger Modellname (erlaubt: Buchstaben, Ziffern und / . _ : -).",
                                    "kind": "warn"}
        return RedirectResponse("/admin", status_code=303)
    if words:
        translate.set_model("words", words)
    if lines:
        translate.set_model("lines", lines)
    request.session["flash"] = {"text": "Modelle gespeichert – gilt für neue Übersetzungen.", "kind": "ok"}
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/modelle/test")
def test_model(request: Request, model: str = Form("")):
    _, redirect = _guard(request)
    if redirect:
        return redirect
    return _page(request, translate.benchmark(model.strip()))
