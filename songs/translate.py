"""Context translation with a language model, in steps per song.

Provider: Groq (free tier, open models, runs in the cloud) when GROQ_API_KEY is set,
otherwise a local Ollama model. Set SONGS2ANKI_PROVIDER=ollama to force local.

1. Lines: the whole song goes in at once, so a sentence running over several
   lines is translated as a sentence ("Rivedo ancora il treno / Allontanarsi"
   -> "Ich sehe den Zug immer noch / wegfahren"). Repeated lines only once.
2. Words: a few lines per call, each with its line translation and its fixed
   token list; the model returns exactly one {token, meaning} per token. The
   echoed token is checked against the real one, so a shifted answer is caught.
   Dictionary forms come from a lookup table (textproc), not from the model.

The model never decides which words exist, it only translates. Every call is
cached, so choruses, re-runs and interrupted runs cost nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time

import httpx

from core import auth, ollama

from . import config, db
from .textproc import LANGS, fold

config.load_env()
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
PROVIDER = os.environ.get("SONGS2ANKI_PROVIDER") or ("groq" if GROQ_API_KEY else "ollama")
MODEL = (
    os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    if PROVIDER == "groq"
    else os.environ.get("OLLAMA_MODEL") or os.environ.get("SONGS2ANKI_MODEL", "qwen3:8b")
)
# Groq's free limits count per model: word meanings (most of the work, needs the best quality) use
# MODEL, line translations and expressions a second free model – twice the tokens per minute.
# (gpt-oss-20b was tried and translated Italian lines clearly worse; qwen3.8-27b matches gpt-oss-120b there)
FAST_MODEL = os.environ.get("GROQ_FAST_MODEL", "qwen/qwen3.8-27b") if PROVIDER == "groq" else MODEL
# Expressions stay on MODEL: Qwen returned none at all for them (tested on "Tornerò"/"Sarà perché ti amo").
MODEL_FOR = {"words": MODEL, "lines": FAST_MODEL, "phrases": MODEL}  # Standard laut Umgebung beim Start
# Standardmodelle je Anbieter (unabhängig davon, womit die App gestartet wurde): /admin kann sie überschreiben
_GROQ_WORDS = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
_GROQ_LINES = os.environ.get("GROQ_FAST_MODEL", "qwen/qwen3.8-27b")
_OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL") or os.environ.get("SONGS2ANKI_MODEL", "qwen3:8b")
PROVIDER_LABELS = {"groq": "Groq (gehostet)", "ollama": "Ollama (lokal)", "eigen": "Eigener Anbieter (OpenAI-kompatibel)"}
# Free-tier lock: stop at 90 % of Groq's free daily limits (gpt-oss-120b: 200K tokens, 1K requests).
# Nothing is ever charged without a payment method at Groq; this also keeps us clear of the limits.
DAILY_TOKENS = int(os.environ.get("GROQ_DAILY_TOKENS", "180000"))
DAILY_REQUESTS = int(os.environ.get("GROQ_DAILY_REQUESTS", "900"))
PROMPT_VERSION = {"lines": "4", "words": "7", "phrases": "4"}
LINES_PER_CALL = 40   # step 1
WORD_LINES_PER_CALL = 12  # step 2: bigger chunks = the instructions are sent less often

LANG_NAMES_EN = {"it": "Italian", "es": "Spanish", "en": "English", "de": "German", "fr": "French", "pt": "Portuguese"}

LINES_PROMPT = """Translate these {src} song lyrics into natural {tgt}, line by line.
Sentences often continue over several lines: translate each line so it reads correctly as part of
its sentence, but only render the content of that line. Some lines may be in another language;
translate them too. Return exactly one {tgt} translation per numbered line, without the numbers.

Song: "{song}"{artist}

Whole song for context:
{lyrics}

Lines to translate:
{numbered}"""

WORDS_PROMPT = """You explain song lyrics word by word to a {tgt} speaker.
For each numbered line, return one [token, meaning] pair per token (same order, same count).
meaning is the {TGT} meaning of that token in exactly this line, short. Only {tgt}, never another language.
If pronouns are attached to the token (Italian stringimi, allontanarsi, amarti), include them in the
meaning ("umarme mich", "sich entfernen", "dich lieben").

{items}"""


PHRASES_PROMPT = """Find fixed {src} multi-word expressions and idioms in these song lines: word groups whose
meaning a learner cannot get by translating the words one by one (e.g. prepositional phrases like
"a causa di", verb idioms, set phrases). Ordinary word combinations are NOT expressions.
Return a list of {{"line": line number, "expression": exact words as they appear in the line,
"meaning": meaning in {tgt}}}. Write every meaning in {TGT}, never in English or another language.
Most lines have none; return an empty list if there are none.

{numbered}"""


class LLMError(RuntimeError):
    pass


# Wird vom Worker gesetzt: hook(text) meldet eine Wartezeit, hook(None) das Ende. So sieht man in der Statusleiste,
# dass die App auf das Groq-Minutenlimit wartet und nicht hängt.
STATUS_HOOK = None


OllamaError = LLMError  # old name


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def usage_today(model: str = MODEL) -> tuple[int, int]:
    """(requests, tokens) used today with a cloud model."""
    row = db.connect().execute(
        "SELECT requests, tokens FROM llm_usage WHERE day = ? AND provider = ? AND model = ?",
        (_today(), provider(), model),
    ).fetchone()
    return (row["requests"], row["tokens"]) if row else (0, 0)


def _record_usage(tokens: int, model: str = MODEL) -> None:
    llm_available_reset()          # Verbrauch hat sich geändert: Statusleiste und Tageslimit neu bewerten
    with db.tx() as c:
        c.execute(
            "INSERT INTO llm_usage(day, provider, model, requests, tokens) VALUES (?, ?, ?, 1, ?) "
            "ON CONFLICT(day, provider, model) DO UPDATE SET requests = llm_usage.requests + 1, tokens = llm_usage.tokens + excluded.tokens",
            (_today(), provider(), model, tokens),
        )


# --- Anbieter und Modelle (Admin-Seite): Überschreibungen liegen in songs.app_config, 60 s gecacht ---------------
SECRET_KEYS = ("groq_key", "eigen_key")                    # werden nie angezeigt
_URL_KEYS = ("ollama_url", "eigen_url")
_MODEL_KEYS = {"groq": {"words": "model_words", "lines": "model_lines"},     # (Schlüssel der ersten Version)
               "ollama": {"words": "ollama_model_words", "lines": "ollama_model_lines"},
               "eigen": {"words": "eigen_model_words", "lines": "eigen_model_lines"}}
CONFIG_KEYS = {"provider", *SECRET_KEYS, *_URL_KEYS,
               *(k for kinds in _MODEL_KEYS.values() for k in kinds.values())}
_CFG_TTL = 60.0
_cfg_cache: tuple[float, dict[str, str]] | None = None
_MODEL_NAME = re.compile(r"[A-Za-z0-9/._:@-]{1,100}")


def valid_model_name(value: str) -> bool:
    return bool(_MODEL_NAME.fullmatch(value or ""))


def custom_allowed() -> bool:
    """Eigene Adressen (Ollama, eigener Anbieter) nur lokal ohne Login oder mit WORTRADAR_ALLOW_CUSTOM_AI=1 –
    sonst könnte man den Server Anfragen an interne Adressen schicken lassen."""
    return os.environ.get("WORTRADAR_ALLOW_CUSTOM_AI") == "1" or not auth.is_configured()


def _config() -> dict[str, str]:
    global _cfg_cache
    hit = _cfg_cache
    if hit is not None and time.monotonic() - hit[0] < _CFG_TTL:
        return hit[1]
    try:
        cfg = {r["key"]: r["value"] for r in db.connect().execute("SELECT key, value FROM app_config")}
    except Exception:  # Tabelle fehlt (alte Datenbank) oder DB kurz weg: Standard verwenden
        cfg = {}
    _cfg_cache = (time.monotonic(), cfg)
    return cfg


def config_reset() -> None:
    global _cfg_cache
    _cfg_cache = None
    ollama.reset_cache()
    llm_available_reset()


def get_config(key: str) -> str:
    return _config().get(key, "")


def set_config(key: str, value: str | None) -> None:
    """Einen Wert festlegen; None oder leer = zurück zum Standard (löschen). Prüft Schlüssel und Format."""
    if key not in CONFIG_KEYS:
        raise ValueError(f"unbekannte Einstellung: {key}")
    value = (value or "").strip() or None
    if value is not None:
        if key == "provider" and value not in PROVIDER_LABELS:
            raise ValueError("Unbekannter Anbieter")
        if key in _URL_KEYS and not ollama.valid_url(value):
            raise ValueError("Ungültige Adresse (muss mit http:// oder https:// beginnen)")
        if key in SECRET_KEYS and (len(value) > 300 or re.search(r"\s", value)):
            raise ValueError("Ungültiger Schlüssel")
        if key.endswith(("model_words", "model_lines")) and not valid_model_name(value):
            raise ValueError("Ungültiger Modellname")
    with db.tx() as c:
        if value is None:
            c.execute("DELETE FROM app_config WHERE key = ?", (key,))
        else:
            c.execute(
                "INSERT INTO app_config(key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, value, db.now()),
            )
    config_reset()


def provider() -> str:
    """Aktiver Anbieter: Admin-Wahl, sonst Umgebung (GROQ_API_KEY → groq, sonst ollama)."""
    p = get_config("provider")
    if p in ("ollama", "eigen") and not custom_allowed():
        p = ""
    return p if p in PROVIDER_LABELS else PROVIDER


def ollama_url() -> str:
    return ollama.base_url(get_config("ollama_url") if custom_allowed() else "")


def default_model(kind: str, prov: str | None = None) -> str:
    prov = prov or provider()
    kind = "words" if kind == "phrases" else kind
    if prov == "groq":
        return _GROQ_LINES if kind == "lines" else _GROQ_WORDS
    return _OLLAMA_MODEL if prov == "ollama" else ""


def model_for(kind: str) -> str:
    """Modell für „words“, „lines“ oder „phrases“: Admin-Wahl für den aktiven Anbieter, sonst dessen Standard."""
    prov = provider()
    kind = "words" if kind == "phrases" else kind        # Redewendungen nutzen das Wort-Modell
    override = get_config(_MODEL_KEYS[prov].get(kind, ""))
    return override or default_model(kind, prov)


def active_models() -> list[str]:
    return sorted({m for k in ("words", "lines", "phrases") if (m := model_for(k))})


def set_model(kind: str, value: str | None, prov: str | None = None) -> None:
    """Modell für „words“ oder „lines“ des Anbieters (Standard: aktiver) festlegen; None = Standard."""
    prov = prov or provider()
    if kind not in _MODEL_KEYS["groq"]:
        raise ValueError(f"unbekannte Art: {kind}")
    set_config(_MODEL_KEYS[prov][kind], value)


def _creds(prov: str) -> tuple[str, str]:
    if prov == "eigen":
        return get_config("eigen_url"), get_config("eigen_key")
    return GROQ_URL, get_config("groq_key") or GROQ_API_KEY


def endpoint() -> tuple[str, str]:
    """(Adresse, Schlüssel) für die OpenAI-kompatible Chat-Schnittstelle des aktiven Anbieters (Groq oder eigener)."""
    return _creds(provider())


_HIDDEN_MODELS = ("whisper", "tts", "guard", "playai", "orpheus", "compound")
_models_cache: dict[tuple[str, str], tuple[float, list[str]]] = {}


def _openai_models(base: str, key: str) -> list[str]:
    """GET {base}/models bei OpenAI-kompatiblen Anbietern; bei Fehler leer."""
    try:
        r = httpx.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"} if key else {}, timeout=10)
        r.raise_for_status()
        return sorted(m["id"] for m in r.json().get("data", []) if not any(x in m["id"].lower() for x in _HIDDEN_MODELS))
    except Exception:  # noqa: BLE001
        return []


def provider_models(prov: str | None = None) -> list[str]:
    """Modelle, die der Anbieter anbietet (Groq/eigener: 10 min gecacht; Ollama: installierte, 10 s gecacht)."""
    prov = prov or provider()
    if prov == "ollama":
        return ollama.chat_models(ollama_url())         # ohne Einbettungs-/OCR-Modelle
    url, key = _creds(prov)
    if not url or (prov == "groq" and not key):
        return []
    base = re.sub(r"/chat/completions/?$", "", url).rstrip("/")
    hit = _models_cache.get((prov, base))
    if hit is not None and time.monotonic() - hit[0] < 600:
        return hit[1]
    models = _openai_models(base, key)
    _models_cache[(prov, base)] = (time.monotonic(), models)
    return models


def groq_models() -> list[str]:
    return provider_models("groq")


# Drei eigene Beispielzeilen für den Modelltest (keine echten Songtexte)
_BENCH_LINES = ["Domani torno a casa", "Il mare è calmo stasera", "Non ho paura del buio"]


def benchmark(model: str) -> dict:
    """Übersetzt die Beispielzeilen mit `model` (ohne Cache) und misst Dauer und Tokens."""
    out = {"ok": False, "ms": 0, "tokens": 0, "output": [], "error": None, "model": model}
    if not valid_model_name(model):
        out["error"] = "Ungültiger Modellname"
        return out
    prov = provider()
    if prov == "groq" and not endpoint()[1]:
        out["error"] = "Für Groq fehlt der API-Schlüssel (Admin oder GROQ_API_KEY)"
        return out
    if prov == "eigen" and not endpoint()[0]:
        out["error"] = "Für den eigenen Anbieter fehlt die Adresse"
        return out
    prompt = LINES_PROMPT.format(
        src=_name("it"), tgt=_name("de"), song="Test", artist="",
        lyrics="(same as the numbered lines below)",
        numbered="\n".join(f"{i + 1}. {l}" for i, l in enumerate(_BENCH_LINES)))
    before = usage_today(model)[1]
    t0 = time.perf_counter()
    try:
        schema = _string_list(len(_BENCH_LINES))
        result = (_ollama(prompt, schema, 1500, 180, model=model) if prov == "ollama"
                  else _groq(prompt, schema, 1500, 60, retries=2, model=model))
        out["output"] = [re.sub(r"^\s*\d+[.)]\s*", "", t).strip() for t in result.get("lines", [])]
        out["ok"] = len(out["output"]) == len(_BENCH_LINES)
        if not out["ok"]:
            out["error"] = f"{len(out['output'])} statt {len(_BENCH_LINES)} Zeilen zurückbekommen"
    except LLMError as e:
        out["error"] = str(e)
    out["ms"] = int((time.perf_counter() - t0) * 1000)
    out["tokens"] = max(0, usage_today(model)[1] - before)
    return out


def budget_exhausted(model: str | None = None) -> bool:
    """Free-tier lock; without a model: is any of the models we need used up?"""
    if provider() != "groq":
        return False                      # Tageslimit gibt es nur beim kostenlosen Groq-Kontingent
    for m in [model] if model else active_models():
        requests, tokens = usage_today(m)
        if tokens >= DAILY_TOKENS or requests >= DAILY_REQUESTS:
            return True
    return False


_LLM_TTL = 30.0
_llm_cache: tuple[float, tuple[bool, str]] | None = None


def llm_available_reset() -> None:
    global _llm_cache
    _llm_cache = None


def llm_available() -> tuple[bool, str]:
    """(ok, label or problem) for the status bar. Das Ergebnis gilt 30 s (die Statusleiste fragt alle paar
    Sekunden, jede Prüfung kostet Datenbank-Abfragen bzw. bei Ollama eine HTTP-Anfrage)."""
    global _llm_cache
    hit = _llm_cache
    if hit is not None and time.monotonic() - hit[0] < _LLM_TTL:
        return hit[1]
    result = _llm_available_uncached()
    _llm_cache = (time.monotonic(), result)
    return result


def _llm_available_uncached() -> tuple[bool, str]:
    prov = provider()
    if prov == "groq":
        if not endpoint()[1]:
            return False, "Groq-Schlüssel fehlt (Admin-Seite oder GROQ_API_KEY in .env)"
        used = " · ".join(f"{m.split('/')[-1]} {usage_today(m)[1]:,}" for m in active_models())
        used = f"{used} / {DAILY_TOKENS:,} Tokens".replace(",", ".")
        if budget_exhausted():
            return False, f"Kostenloser Tagesrahmen aufgebraucht ({used}) – morgen geht es weiter"
        return True, f"Groq heute: {used}"
    if prov == "eigen":
        url, _ = endpoint()
        if not url or not model_for("words"):
            return False, "Eigener Anbieter: Adresse und Modell fehlen (Admin-Seite)"
        return True, f"{url.split('//')[-1].split('/')[0]} · {' · '.join(active_models())}"
    res = ollama.list_models(ollama_url())
    if not res["ok"]:
        return False, "Ollama läuft nicht (ollama serve starten)"
    url = ollama_url()
    missing = [m for m in active_models() if not ollama.installed(m, url)]
    if missing:
        da = [m for m in ollama.chat_models(url) if m not in missing]
        tipp = f" – installiert ist {', '.join(da[:3])} (im Admin auswählen)" if da else ""
        return False, f"Modell {missing[0]} fehlt: „ollama pull {missing[0]}“{tipp}"
    nochat = [m for m in active_models() if not ollama.can_chat(m, url)]
    if nochat:
        return False, f"Modell {nochat[0]} kann nicht übersetzen (nur Einbettungen/OCR) – im Admin ein anderes wählen"
    return True, f"Ollama · {' · '.join(active_models())}"


ollama_available = llm_available  # old name


def _name(lang: str) -> str:
    return LANG_NAMES_EN.get(lang, lang)


def _chat(prompt: str, schema: dict, kind: str = "words", max_tokens: int = 4096, timeout: float = 600) -> dict:
    """One cached structured-output call; max_tokens stops runaway answers."""
    key = hashlib.sha256(
        f"{PROMPT_VERSION[kind]}|{provider()}:{model_for(kind)}|{json.dumps(schema)}|{prompt}".encode()
    ).hexdigest()
    row = db.connect().execute("SELECT response FROM translation_cache WHERE key = ?", (key,)).fetchone()
    if row:
        return json.loads(row["response"])
    if provider() == "ollama":
        result = _ollama(prompt, schema, max_tokens, timeout, model=model_for(kind))
    else:
        result = _groq(prompt, schema, max_tokens, timeout, model=model_for(kind))
    with db.tx() as c:
        c.execute(
            "INSERT INTO translation_cache(key, response, created_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET response = excluded.response, created_at = excluded.created_at",
            (key, json.dumps(result, ensure_ascii=False), db.now()),
        )
    return result


def _ollama(prompt: str, schema: dict, max_tokens: int, timeout: float, model: str | None = None) -> dict:
    try:
        r = httpx.post(
            f"{ollama_url()}/api/chat",
            json={
                "model": model or model_for("words"),
                "messages": [{"role": "user", "content": prompt}],
                "format": schema,
                "stream": False,
                "options": {"temperature": 0, "seed": 1, "num_ctx": 8192, "num_predict": max_tokens},
            },
            timeout=timeout,
        )
        r.raise_for_status()
        return json.loads(r.json()["message"]["content"])
    except (httpx.HTTPError, KeyError, json.JSONDecodeError) as e:
        raise LLMError(str(e)) from e


def strict_schema(schema):
    """Groq strict mode: every object closed (additionalProperties: false), no item-count limits.

    Our own validation checks the counts afterwards anyway.
    """
    if isinstance(schema, dict):
        out = {k: strict_schema(v) for k, v in schema.items() if k not in ("minItems", "maxItems")}
        if out.get("type") == "object":
            out["additionalProperties"] = False
            out["required"] = list(out.get("properties", {}))
        return out
    if isinstance(schema, list):
        return [strict_schema(v) for v in schema]
    return schema


def _reasoning_off(model: str) -> dict:
    """As little "thinking" as the model allows: gpt-oss knows low/medium/high, Qwen can switch it off."""
    if "gpt-oss" in model:
        return {"reasoning_effort": "low", "include_reasoning": False}
    if "qwen" in model:
        return {"reasoning_effort": "none"}
    return {}


def _groq(prompt: str, schema: dict, max_tokens: int, timeout: float, retries: int = 8, model: str = MODEL) -> dict:
    """OpenAI-compatible call (Groq or own provider); waits and retries when a per-minute limit is hit."""
    url, key = endpoint()
    prov = provider()
    label = PROVIDER_LABELS.get(prov, prov).split(" (")[0]
    if not model:
        raise LLMError("Kein Modell gewählt (Admin-Seite)")
    if not url:
        raise LLMError("Keine Adresse für den Anbieter eingetragen (Admin-Seite)")
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "seed": 1,
        "max_completion_tokens": max_tokens,
        **(_reasoning_off(model) if prov == "groq" else {}),  # reasoning tokens count against the daily limit
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": strict_schema(schema)},
        },
    }
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    for attempt in range(retries):
        if budget_exhausted(model):  # free-tier lock (Groq only), checked before every single request
            raise LLMError("Kostenloser Tagesrahmen aufgebraucht – morgen geht es weiter")
        try:
            r = httpx.post(url, json=body, headers=headers, timeout=timeout)
        except httpx.HTTPError as e:
            if attempt == retries - 1:
                raise LLMError(str(e)) from e
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 429:  # per-minute limit: wait as told, then try again
            if "per day" in r.text or "TPD" in r.text or "RPD" in r.text:
                raise LLMError(f"{label}-Tageslimit erreicht – morgen geht es weiter")
            wait = float(r.headers.get("retry-after") or 10) + 0.5
            if STATUS_HOOK:
                STATUS_HOOK(f"{label}-Minutenlimit – warte {wait:.0f} s …")
            time.sleep(wait)
            if STATUS_HOOK:
                STATUS_HOOK(None)
            continue
        if r.status_code >= 500:
            time.sleep(2 ** attempt)
            continue
        if r.status_code != 200:
            raise LLMError(f"{label} {r.status_code}: {r.text[:300]}")
        data = r.json()
        _record_usage(int((data.get("usage") or {}).get("total_tokens") or 0), model)
        try:
            return json.loads(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            raise LLMError(f"{label}-Antwort unlesbar: {e}") from e
    raise LLMError(f"{label} antwortet nicht (zu viele Versuche)")


def _string_list(n: int) -> dict:
    return {
        "type": "object",
        "properties": {"lines": {"type": "array", "items": {"type": "string"}, "minItems": n, "maxItems": n}},
        "required": ["lines"],
    }


# --- step 1: lines ----------------------------------------------------------


def translate_lines(
    lyrics: list[str], distinct: list[str], src: str, tgt: str, song: str = "", artist: str | None = None
) -> list[str]:
    """Translations aligned to `distinct`, each made with the whole song as context."""
    out: list[str] = []
    for k in range(0, len(distinct), LINES_PER_CALL):
        chunk = distinct[k:k + LINES_PER_CALL]
        numbered = "\n".join(f"{i + 1}. {l}" for i, l in enumerate(chunk))
        whole = lyrics != chunk  # repeats or several chunks: the full song adds context; else it is the same text
        prompt = LINES_PROMPT.format(
            src=_name(src), tgt=_name(tgt), song=song, artist=f" by {artist}" if artist else "",
            lyrics="\n".join(lyrics) if whole else "(same as the numbered lines below)", numbered=numbered,
        )
        lines = _chat(prompt, _string_list(len(chunk)), "lines").get("lines", [])
        if len(lines) != len(chunk):
            lines = [_single_line(l, src, tgt) for l in chunk]
        out += [re.sub(r"^\s*\d+[.)]\s*", "", t).strip() for t in lines]
    return out


def _single_line(line: str, src: str, tgt: str) -> str:
    prompt = f'Translate this {_name(src)} song line into natural {_name(tgt)}: "{line}"'
    return _chat(prompt, _string_list(1), "lines")["lines"][0]


# --- step 3: fixed expressions ----------------------------------------------


def find_expressions(lines: list[str], src: str, tgt: str) -> list[list[tuple[str, str]]]:
    """Per line: (expression, meaning) pairs as proposed by the model, unchecked.

    The caller keeps only expressions whose words stand together in the line. A flat
    schema keeps constrained decoding fast (nested limited arrays slow Ollama to a crawl).
    """
    item = {
        "type": "object",
        "properties": {"line": {"type": "integer"}, "expression": {"type": "string"}, "meaning": {"type": "string"}},
        "required": ["line", "expression", "meaning"],
    }
    out: list[list[tuple[str, str]]] = []
    for k in range(0, len(lines), LINES_PER_CALL):
        chunk = lines[k:k + LINES_PER_CALL]
        schema = {"type": "object", "properties": {"expressions": {"type": "array", "items": item}},
                  "required": ["expressions"]}
        prompt = PHRASES_PROMPT.format(src=_name(src), tgt=_name(tgt), TGT=_name(tgt).upper(),
                                       numbered="\n".join(f"{i + 1}. {l}" for i, l in enumerate(chunk)))
        try:
            answer = _chat(prompt, schema, "phrases", max_tokens=40 * len(chunk) + 200, timeout=180).get("expressions", [])
        except LLMError:
            answer = []  # expressions are a bonus: never block a song because of them
        per_line: list[list[tuple[str, str]]] = [[] for _ in chunk]
        for e in answer if isinstance(answer, list) else []:
            n = e.get("line") if isinstance(e, dict) else None
            if isinstance(n, int) and 1 <= n <= len(chunk):
                per_line[n - 1].append((str(e.get("expression", "")).strip(), str(e.get("meaning", "")).strip()))
        out += per_line
    return out


# --- step 2: words ----------------------------------------------------------


def _words_schema(n: int) -> dict:
    # [token, meaning] pairs: half the output of {"token": …, "meaning": …} objects (the free tier
    # is limited in tokens per minute); the echoed token still lets us catch a shifted answer
    entry = {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2}
    return {
        "type": "object",
        "properties": {"lines": {"type": "array", "minItems": n, "maxItems": n, "items": {"type": "array", "items": entry}}},
        "required": ["lines"],
    }


def translate_words(items: list[dict], tgt: str) -> list[list[str]]:
    """items: [{"line", "lang", "translation", "tokens"}] -> per line, one meaning per token."""
    results: list[list[str] | None] = []
    for k in range(0, len(items), WORD_LINES_PER_CALL):
        chunk = items[k:k + WORD_LINES_PER_CALL]
        answer = _chat(_words_prompt(chunk, tgt), _words_schema(len(chunk))).get("lines", [])
        for i, item in enumerate(chunk):
            words = answer[i] if i < len(answer) else None
            results.append(_aligned(words, item["tokens"]))
    # lines the model could not align: retry alone, then token by token
    for i, item in enumerate(items):
        if results[i] is None:
            answer = _chat(_words_prompt([item], tgt), _words_schema(1)).get("lines", [])
            results[i] = _aligned(answer[0] if answer else None, item["tokens"]) or _token_by_token(item, tgt)
    return results  # type: ignore[return-value]


def _words_prompt(chunk: list[dict], tgt: str) -> str:
    items = "\n".join(
        f'{j + 1}. {_name(it["lang"])}: "{it["line"]}"\n'
        f'   {_name(tgt)}: "{it["translation"]}"\n'
        f'   tokens: {json.dumps(it["tokens"], ensure_ascii=False)}'
        for j, it in enumerate(chunk)
    )
    return WORDS_PROMPT.format(tgt=_name(tgt), TGT=_name(tgt).upper(), items=items)


def _aligned(words, tokens: list[str]) -> list[str] | None:
    """Meanings if the answer matches the tokens one to one, else None."""
    if not isinstance(words, list) or len(words) != len(tokens):
        return None
    out = []
    for w, tok in zip(words, tokens):
        if isinstance(w, dict):  # older cached answers
            w = [w.get("token", ""), w.get("meaning", "")]
        if not isinstance(w, list) or len(w) != 2 or fold(str(w[0])).strip() != fold(tok).strip():
            return None
        meaning = str(w[1]).strip()
        if not meaning:
            return None
        out.append(meaning)
    return out


def _token_by_token(item: dict, tgt: str) -> list[str]:
    schema = {"type": "object", "properties": {"meaning": {"type": "string"}}, "required": ["meaning"]}
    out = []
    for i, tok in enumerate(item["tokens"]):
        prompt = (
            f'In the {_name(item["lang"])} song line "{item["line"]}" ({_name(tgt)}: "{item["translation"]}"), '
            f'what does token #{i + 1} "{tok}" mean? Short meaning in {_name(tgt)}.'
        )
        out.append((_chat(prompt, schema).get("meaning") or "?").strip())
    return out


def target_languages() -> dict[str, str]:
    return LANGS
