"""Admin-Seite: Anbieter (Groq, Ollama, eigener OpenAI-kompatibler Server) und Modelle für die Song-Übersetzung."""
from __future__ import annotations

import os
from urllib.parse import urlparse

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from core import auth, ollama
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


def db_info() -> dict:
    """Mit welcher Datenbank arbeitet die App? (ohne Zugangsdaten) – hilft zu sehen, ob wirklich lokal."""
    u = urlparse(os.environ.get("DATABASE_URL", ""))
    host = u.hostname or "lokaler Socket"
    local = host in ("localhost", "127.0.0.1", "::1", "lokaler Socket")
    return {"host": host, "name": u.path.lstrip("/"), "local": local}


def _flash(request: Request, text: str, kind: str = "ok") -> RedirectResponse:
    request.session["flash"] = {"text": text, "kind": kind}
    return RedirectResponse("/admin", status_code=303)


def _page(request: Request, result: dict | None = None):
    prov = translate.provider()
    models = {}
    for kind in ("words", "lines"):
        current = translate.model_for(kind)
        default = translate.default_model(kind, prov)
        models[kind] = {"current": current, "default": default, "custom": current != default}
    usage = [{"model": m, "tokens": translate.usage_today(m)[1], "requests": translate.usage_today(m)[0]}
             for m in translate.active_models()]
    return templates.TemplateResponse(request, "admin.html", {
        "request": request, "active": "settings", "flash": request.session.pop("flash", None),
        "provider": prov, "providers": translate.PROVIDER_LABELS, "custom_allowed": translate.custom_allowed(),
        "ollama_url": translate.get_config("ollama_url") or ollama.base_url(),
        "eigen_url": translate.get_config("eigen_url"),
        "has_groq_key": bool(translate.get_config("groq_key") or translate.GROQ_API_KEY),
        "has_eigen_key": bool(translate.get_config("eigen_key")),
        "models": models, "usage": usage, "daily_tokens": translate.DAILY_TOKENS,
        "show_usage": prov == "groq", "db": db_info(), "result": result})


@router.get("/admin")
def admin(request: Request):
    _, redirect = _guard(request)
    return redirect or _page(request)


@router.get("/admin/modelle/liste")
def model_list(request: Request, provider: str = "", url: str = ""):
    """Modelle des Anbieters als JSON (die Seite lädt sie nachträglich, damit sie nie auf Ollama/Groq warten muss).
    Mit `url` lässt sich eine noch nicht gespeicherte Ollama-Adresse ausprobieren."""
    _, redirect = _guard(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nicht erlaubt", "models": []}, status_code=403)
    provider = provider if provider in translate.PROVIDER_LABELS else translate.provider()
    if provider == "ollama":
        if url and (not translate.custom_allowed() or not ollama.valid_url(url)):
            return JSONResponse({"ok": False, "error": "Adresse nicht erlaubt", "models": []})
        res = ollama.list_models(url or translate.ollama_url())
        models = [m for m in res["models"] if m.get("chat", True)]   # Einbettungs-/OCR-Modelle übersetzen nicht
        return JSONResponse({"ok": res["ok"], "error": res["error"], "models": models,
                             "url": res["url"], "hidden": len(res["models"]) - len(models)})
    names = translate.provider_models(provider)
    return JSONResponse({"ok": bool(names), "models": [{"name": n, "size_gb": None} for n in names],
                         "error": None if names else "Keine Modellliste erhalten (Adresse/Schlüssel prüfen)"})


@router.post("/admin/anbieter")
def save_provider(request: Request, provider: str = Form(""), ollama_url: str = Form(""), eigen_url: str = Form(""),
                  groq_key: str = Form(""), eigen_key: str = Form(""),
                  clear_groq_key: str = Form(""), clear_eigen_key: str = Form("")):
    _, redirect = _guard(request)
    if redirect:
        return redirect
    if provider not in translate.PROVIDER_LABELS:
        return _flash(request, "Unbekannter Anbieter.", "warn")
    if (provider in ("ollama", "eigen") or ollama_url.strip() or eigen_url.strip()) and not translate.custom_allowed():
        return _flash(request, "Eigene Adressen sind online gesperrt (Schutz des Servers). "
                               "Erlaubt mit WORTRADAR_ALLOW_CUSTOM_AI=1.", "warn")
    try:
        default_ollama = ollama.base_url("")
        translate.set_config("ollama_url", None if ollama_url.strip().rstrip("/") in ("", default_ollama) else ollama_url)
        translate.set_config("eigen_url", eigen_url)
        for key, value, clear in (("groq_key", groq_key, clear_groq_key), ("eigen_key", eigen_key, clear_eigen_key)):
            if clear:
                translate.set_config(key, None)
            elif value.strip():
                translate.set_config(key, value)
        translate.set_config("provider", provider)
    except ValueError as e:
        return _flash(request, str(e), "warn")
    return _flash(request, f"Anbieter gespeichert: {translate.PROVIDER_LABELS[provider]}.")


@router.post("/admin/modelle")
def save_models(request: Request, words: str = Form(""), lines: str = Form(""), reset: str = Form("")):
    _, redirect = _guard(request)
    if redirect:
        return redirect
    if reset:
        translate.set_model("words", None)
        translate.set_model("lines", None)
        return _flash(request, "Standardmodelle gelten wieder.")
    words, lines = words.strip(), lines.strip()
    if any(v and not translate.valid_model_name(v) for v in (words, lines)):
        return _flash(request, "Ungültiger Modellname (erlaubt: Buchstaben, Ziffern und / . _ : @ -).", "warn")
    if words:
        translate.set_model("words", words)
    if lines:
        translate.set_model("lines", lines)
    return _flash(request, "Modelle gespeichert – gilt für neue Übersetzungen.")


@router.post("/admin/modelle/test")
def test_model(request: Request, model: str = Form("")):
    _, redirect = _guard(request)
    if redirect:
        return redirect
    return _page(request, translate.benchmark(model.strip()))
