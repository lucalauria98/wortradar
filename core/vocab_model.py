"""Wortschatzmodell von WortRadar.

Idee (gestuetzt auf Vokabelforschung, vgl. IRT-basierte Tests wie LexTALE
oder den Polish Vocabulary Size Test): Die Wahrscheinlichkeit, ein Wort zu
kennen, haengt stark von seiner Korpus-Frequenz ab. Wir testen eine kleine
Stichprobe quer ueber die Frequenzbaender (Zipf-Skala 1..7) und fitten

    P(kennt Wort | zipf) = g + (1 - g) * sigmoid(a * (zipf - b))

g  = Guessing-Rate, geschaetzt aus den Ja-Antworten auf Pseudowoerter
b  = "Schwellen-Zipf": dort liegt die 50%-Grenze des Lerners
a  = Steilheit der Kurve

Damit bekommt JEDES englische Wort sofort eine Kenn-Wahrscheinlichkeit
(Prior). Explizite Antworten (Dokument-Quiz, Lernkarten) ueberschreiben
den Prior pro Wort. Je mehr du interagierst, desto genauer wird alles.
"""
from __future__ import annotations

import functools
import math
import random
import time

import numpy as np
from scipy.optimize import minimize
from wordfreq import top_n_list, zipf_frequency

from . import db
from .nlp import FUNCTION_WORDS
from .pseudowords import PSEUDOWORDS

# Frequenzbaender (Zipf): von "kennt fast jeder Lerner" bis "sehr selten"
BANDS = [
    (6.0, 7.5), (5.4, 6.0), (4.8, 5.4), (4.2, 4.8),
    (3.6, 4.2), (3.0, 3.6), (2.4, 3.0), (1.7, 2.4),
]
WORDS_PER_BAND = 6
# Genug für eine stabile Rate-Quote (g), aber nicht so viele, dass der Test
# sich nach "lauter Quatschwörtern" anfühlt (Nutzer-Feedback).
PSEUDO_PER_TEST = 6

# Defaults, solange kein Test gemacht wurde (mittlerer Lerner, deutlich
# als "unkalibriert" markiert in der UI)
DEFAULT_A, DEFAULT_B, DEFAULT_G = 1.8, 4.2, 0.0

# 3 Level statt eines langen Tests (Nutzer-Feedback: nicht zu frueh ueberfordern/langweilen).
# Level 1 reicht fuer eine grobe Kalibrierung, Level 2/3 verfeinern sie.
LEVEL_SIZES: list[int | None] = [15, 20, None]  # None = der Rest aller Items


def level_bounds(level: int, total: int) -> tuple[int, int]:
    """[lo, hi) Item-Index-Bereich fuer dieses Level (1-basiert)."""
    lo = 0
    for lv, size in enumerate(LEVEL_SIZES, start=1):
        hi = total if size is None else min(total, lo + size)
        if lv == level:
            return lo, hi
        lo = hi
    return lo, lo


N_LEVELS = len(LEVEL_SIZES)


# ------------------------------------------------------------ Testpool ----
def _build_pool() -> dict[str, list[list]]:
    """Kandidaten je Band aus der wordfreq-Top-Liste, nur saubere Grundformen."""
    try:
        from lemminflect import getAllLemmas
    except ImportError:  # pragma: no cover
        getAllLemmas = lambda w: {}
    pool: dict[str, list[list]] = {f"{lo}-{hi}": [] for lo, hi in BANDS}
    seen: set[str] = set()
    for w in top_n_list("en", 40000):
        if not w.isalpha() or len(w) < 3 or w in FUNCTION_WORDS or w in seen:
            continue
        z = zipf_frequency(w, "en")
        band = next((f"{lo}-{hi}" for lo, hi in BANDS if lo <= z < hi), None)
        if band is None:
            continue
        cands = getAllLemmas(w) or {}
        base_forms = {lm.lower() for tup in cands.values() for lm in tup}
        if base_forms and w not in base_forms:
            continue  # flektierte Form -> nicht als Testwort verwenden
        pool[band].append([w, round(z, 2)])
        seen.add(w)
    return pool


_POOL: dict[str, list[list]] | None = None


def get_pool() -> dict[str, list[list]]:
    """Testpool (40k-Wortliste aus wordfreq, für alle Nutzer identisch): einmal pro Prozess aus der DB laden."""
    global _POOL
    if _POOL is not None:
        return _POOL
    pool = db.meta_get_json("test_pool")
    if not pool:
        pool = _build_pool()
        db.meta_set_json("test_pool", pool)
    _POOL = pool
    return pool


def make_test_items(seed: int | None = None) -> list[dict]:
    """Zufaellige Testitems: echte Woerter ueber alle Baender + Pseudowoerter."""
    rng = random.Random(seed)
    pool = get_pool()
    items: list[dict] = []
    for band, cands in pool.items():
        take = rng.sample(cands, min(WORDS_PER_BAND, len(cands)))
        for w, z in take:
            items.append({"word": w, "zipf": z, "pseudo": False})
    for w in rng.sample(PSEUDOWORDS, PSEUDO_PER_TEST):
        items.append({"word": w, "zipf": 0.0, "pseudo": True})
    rng.shuffle(items)
    return items


def mc_options(word: str, zipf: float, correct_de: str, seed: int, n: int = 4) -> list[str] | None:
    """4 deutsche Bedeutungen zur Auswahl (1 richtige + Distraktoren aus dem gleichen
    Frequenzband), fuer den "Genau"-Modus. None, wenn zu wenig Distraktoren im
    Woerterbuch stehen (dann bleibt es bei der einfachen Ja/Nein-Frage)."""
    band = next((cands for (lo, hi), cands in zip(BANDS, get_pool().values()) if lo <= zipf < hi), [])
    others = [w for w, _ in band if w != word][:300]  # reicht als Distraktor-Pool, haelt die Abfrage klein
    de_map = db.dict_lookup(others)
    pool = sorted({de for de in de_map.values() if de and de.lower() != correct_de.lower()})
    rng = random.Random(seed)
    if len(pool) < n - 1:
        return None
    options = rng.sample(pool, n - 1) + [correct_de]
    rng.shuffle(options)
    return options


# ---------------------------------------------------------------- Fit ----
def _sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def fit_curve(answers: list[dict]) -> dict:
    """answers: [{zipf, pseudo, answer(bool)}] -> {a, b, g, n_real, n_pseudo}"""
    pseudo = [x for x in answers if x["pseudo"]]
    real = [x for x in answers if not x["pseudo"]]
    g = 0.0
    if pseudo:
        g = sum(1 for x in pseudo if x["answer"]) / len(pseudo)
    g = float(min(max(g, 0.0), 0.45))

    z = np.array([x["zipf"] for x in real], dtype=float)
    y = np.array([1.0 if x["answer"] else 0.0 for x in real])

    def nll(params):
        a, b = params
        p = g + (1 - g) * _sigmoid(a * (z - b))
        p = np.clip(p, 1e-6, 1 - 1e-6)
        # leichte Regularisierung haelt den Fit bei Extremantworten stabil
        return -np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)) \
            + 0.05 * (params[0] - DEFAULT_A) ** 2

    best = minimize(
        nll, x0=[DEFAULT_A, DEFAULT_B], method="L-BFGS-B",
        bounds=[(0.4, 6.0), (0.8, 7.5)],
    )
    a, b = (float(v) for v in best.x)
    return {"a": a, "b": b, "g": g, "n_real": len(real), "n_pseudo": len(pseudo)}


# Modell je Nutzer, 60 s im Speicher: fast jede Seite braucht es (Bibliothek, Dokument, Quiz, Einstellungen).
# Alle Schreibzugriffe gehen über save_model()/forget_model_cache() – nie meta_set_json("vocab_model") direkt.
_MODEL_TTL = 60.0
_model_cache: dict[str, tuple[float, dict | None]] = {}


def forget_model_cache() -> None:
    _model_cache.clear()


def save_model(params: dict | None) -> None:
    db.meta_set_json("vocab_model", params)
    _model_cache[db._uid()] = (time.monotonic(), dict(params) if params else None)


def load_model() -> dict | None:
    uid = db._uid()
    hit = _model_cache.get(uid)
    if hit is not None and time.monotonic() - hit[0] < _MODEL_TTL:
        return dict(hit[1]) if hit[1] else None
    params = db.meta_get_json("vocab_model")
    _model_cache[uid] = (time.monotonic(), dict(params) if params else None)
    return params


def is_calibrated() -> bool:
    return load_model() is not None


def reconcile_status_after_calibration(params: dict) -> int:
    """Nach einer (neuen) Kalibrierung: Lemmata, die nur pauschal (nie gelernt,
    kein FSRS-Fortschritt) auf 'unknown' gesetzt wurden, aber laut dem neuen Modell
    klar bekannt sind (p >= 0.9), zurueck auf 'ungetestet' setzen - sie fallen dann
    aus allen Decks. Echte Lernfortschritte bleiben immer unberuehrt. Liefert die
    Anzahl der zurueckgesetzten Woerter."""
    candidates = db.unknown_without_progress()
    ids = [r["lemma_id"] for r in candidates
           if p_known_from_zipf(r["zipf"] or 0.0, params) >= 0.9]
    db.reset_status(ids)
    return len(ids)


def p_known_from_zipf(zipf: float, params: dict | None = None) -> float:
    """Prior-Wahrscheinlichkeit, dass der Lerner ein Wort dieses Zipf kennt."""
    if params is None:
        params = load_model() or {"a": DEFAULT_A, "b": DEFAULT_B, "g": 0.0}
    if zipf <= 0:
        return 0.05  # nicht im Korpus (Slang, Tippfehler, sehr selten)
    raw = 1.0 / (1.0 + math.exp(-params["a"] * (zipf - params["b"])))
    return float(min(max(raw, 0.01), 0.995))


def effective_p(status: str | None, zipf: float, params: dict | None = None) -> float:
    """Kombiniert expliziten Status mit dem Frequenz-Prior."""
    if status == "known":
        return 1.0
    if status == "ignored":
        return 1.0  # zaehlt nicht gegen die Coverage (z. B. Eigennamen)
    if status == "unknown":
        return 0.0
    if status == "learning":
        return 0.5
    return p_known_from_zipf(zipf, params)


# ------------------------------------------------- Wortschatz-Schaetzung ----
@functools.lru_cache(maxsize=64)
def _prior_sum(a: float, b: float) -> int:
    """Summe der Priors über den Testpool – hängt nur von a und b ab (g geht nicht in den Prior ein)."""
    params = {"a": a, "b": b, "g": 0.0}
    total = 0.0
    for band in get_pool().values():
        for _, z in band:
            total += p_known_from_zipf(z, params)
    return int(total)


def estimate_vocab_size(params: dict | None = None) -> int:
    """Grobe Schaetzung der gekannten Wortfamilien: Summe der Priors ueber
    die Grundformen der 40k haeufigsten Woerter."""
    if params is None:
        params = load_model()
    if params is None:
        return 0
    # Funktions-/Kernwortschatz, der im Pool bewusst fehlt, pauschal dazu
    return _prior_sum(float(params["a"]), float(params["b"])) + len(FUNCTION_WORDS)
