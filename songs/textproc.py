"""Deterministic text processing: lyrics cleanup, tokenizing, language detection.

The tokenizer is the single source of truth for "every word of a song".
spaCy is only used to annotate tokens (lemma, part of speech), never to decide
which words exist, so a model error can never drop a word.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

LETTER = r"[^\W\d_]"
APOS = "'’ʼ`"
# optional leading apostrophe ('na, 'o), letters, inner apostrophes (l'amore),
# optional trailing apostrophe (po', vuo')
WORD_RE = re.compile(
    rf"(?:(?<!{LETTER})[{APOS}](?={LETTER}))?{LETTER}+(?:[{APOS}]{LETTER}+)*[{APOS}]?"
)
# languages where "l'amore" is two words (article + noun)
ELISION_LANGS = {"it", "fr", "ca"}

SECTION_TAG_RE = re.compile(r"^\s*[\[(](?:[^\])]*)[\])]\s*$")  # [Chorus], (Rit.)

LANGS = {
    "it": "Italienisch",
    "es": "Spanisch",
    "en": "Englisch",
    "de": "Deutsch",
    "fr": "Französisch",
    "pt": "Portugiesisch",
}

SPACY_MODELS = {
    "it": "it_core_news_lg",
    "es": "es_core_news_lg",
    "en": "en_core_web_lg",
    "de": "de_core_news_lg",
    "fr": "fr_core_news_lg",
    "pt": "pt_core_news_lg",
}


# spaCy is reliable for these closed word classes, the dictionary for the rest
FUNCTION_POS = {"DET", "ADP", "CCONJ", "SCONJ", "PRON", "AUX", "ADV", "NUM", "INTJ", "PART"}

# elided forms whose full form is unambiguous enough to state as a note
ELISIONS = {
    "it": {
        "l'": "lo / la", "un'": "una", "dell'": "dello / della", "all'": "allo / alla",
        "dall'": "dallo / dalla", "nell'": "nello / nella", "sull'": "sullo / sulla", "coll'": "collo / colla",
        "c'": "ci", "d'": "di", "m'": "mi", "t'": "ti", "s'": "si", "v'": "vi", "n'": "ne",
        "quest'": "questo / questa", "quell'": "quello / quella", "com'": "come", "dov'": "dove",
        "cos'": "cosa", "sant'": "santo / santa", "bell'": "bello / bella", "tutt'": "tutto / tutta",
        "po'": "poco", "mo'": "modo", "be'": "bene", "de'": "dei", "a'": "ai",
        "'na": "una", "'nu": "uno", "'o": "il / lo", "'e": "i / le",
    },
}
NOTE_TEMPLATES = {
    "de": "Kurzform von {}", "en": "short for {}", "es": "forma corta de {}",
    "fr": "forme courte de {}", "it": "forma breve di {}", "pt": "forma curta de {}",
}

# pronouns that can be attached to Italian verbs, longest first (stringimi, daglielo, stammi)
CLITICS_IT = sorted(
    ["glielo", "gliela", "glieli", "gliele", "gliene", "melo", "mela", "meli", "mele", "mene", "telo", "tela",
     "teli", "tele", "tene", "selo", "sela", "seli", "sele", "sene", "celo", "cela", "ceni", "velo", "vela",
     "vene", "mmi", "tti", "cci", "lla", "llo", "gli", "mi", "ti", "si", "ci", "vi", "lo", "la", "li", "le", "ne"],
    key=len, reverse=True,
)
# sta-mmi, fa-tti: the doubled consonant belongs to the pronoun mi, ti, ...
CLITIC_SHOWN = {"mmi": "mi", "tti": "ti", "cci": "ci", "lla": "la", "llo": "lo"}


@lru_cache(maxsize=None)
def lemma_table(lang: str):
    """Form -> lemma dictionary from spacy-lookups-data, or None for unsupported languages."""
    try:
        from spacy.lookups import load_lookups

        table = load_lookups(lang, ["lemma_lookup"]).get_table("lemma_lookup")
    except Exception:
        return None
    return table, frozenset(table.values())


@dataclass(frozen=True)
class Clitic:
    verb: str        # verb part as written: "stringi", "allontanare", "lasciate"
    pronoun: str     # attached pronoun: "mi", "si", "glielo"
    infinitive: str  # dictionary form of the verb: "stringere"


def split_clitic(surface: str, lang: str) -> Clitic | None:
    """Italian verb with attached pronoun(s): stringimi -> stringi + mi (stringere)."""
    lookup = lemma_table(lang) if lang == "it" else None
    if lookup is None:
        return None
    table, lemmas = lookup
    form = normalize_form(surface)
    if form in table or form in lemmas:  # a word of its own (parla, bella)
        return None
    for clitic in CLITICS_IT:
        stem = form[: -len(clitic)]
        if not form.endswith(clitic) or len(stem) < 2:
            continue
        # aspetta-mi, amar-ti -> amare, porta-mi -> portare, lasciate-mi -> lasciare
        for cand in (stem, stem + "e", stem + "re", stem[:-2] + "re"):
            lemma = table.get(cand) or (cand if cand in lemmas else None)
            if lemma and lemma.endswith("re"):
                verb = lemma if stem + "e" == lemma else stem  # amar-ti: show the infinitive "amare"
                return Clitic(verb, CLITIC_SHOWN.get(clitic, clitic), lemma)
    return None


def dictionary_lemma(surface: str, lang: str) -> str | None:
    """Dictionary form from the lookup table; handles attached pronouns."""
    lookup = lemma_table(lang)
    if lookup is None:
        return None
    table, lemmas = lookup
    form = normalize_form(surface)
    if form in table:
        return table[form]
    if form in lemmas:
        return form
    cl = split_clitic(surface, lang)
    if cl is None:
        return None
    if cl.pronoun == "si" and cl.verb == cl.infinitive:
        return cl.infinitive[:-1] + "si"  # reflexive verb: allontanarsi
    return cl.infinitive


def choose_lemma(spacy_lemma: str | None, pos: str | None, surface: str, lang: str) -> str:
    if pos in FUNCTION_POS and spacy_lemma:
        return spacy_lemma.lower().replace(" ", " + ")  # "dei" -> "di + il"
    spacy_lemma = (spacy_lemma or "").lower()
    lookup = lemma_table(lang)
    # the dictionary does not know the word class ("lacrima" -> verb "lacrimare"),
    # so for nouns/adjectives spaCy wins as long as it names a real word
    if pos in ("NOUN", "ADJ") and lookup is not None and spacy_lemma in lookup[1]:
        return spacy_lemma
    found = dictionary_lemma(surface, lang)
    if found:
        return found
    # without a dictionary hit, never show an invented word (spaCy: "fà" -> "fàre")
    if spacy_lemma and (lookup is None or spacy_lemma in lookup[1]):
        return spacy_lemma
    return normalize_form(surface)


def form_note(surface: str, lemma: str | None, pos: str | None, lang: str, tgt: str) -> str:
    """Deterministic note: attached pronouns (stringi + mi), elisions (l'), truncations (cuor)."""
    cl = split_clitic(surface, lang)
    if cl:
        return f"{cl.verb} + {cl.pronoun}"
    form = normalize_form(surface)
    full = ELISIONS.get(lang, {}).get(form)
    lemma = (lemma or "").lower()
    if (
        not full
        and pos in ("NOUN", "VERB", "ADJ", "ADV")
        and form[-1:] in ("l", "n", "r", "m")
        and len(lemma) == len(form) + 1
        and lemma.startswith(form)
        and lemma[-1] in "aeo"
    ):
        full = lemma
    return NOTE_TEMPLATES.get(tgt, NOTE_TEMPLATES["en"]).format(full) if full else ""


@dataclass(frozen=True)
class Token:
    idx: int
    start: int
    end: int
    surface: str

    @property
    def form(self) -> str:
        return normalize_form(self.surface)


def normalize_form(surface: str) -> str:
    s = unicodedata.normalize("NFC", surface).lower()
    for a in APOS:
        s = s.replace(a, "'")
    return s


def fold(text: str) -> str:
    """Lowercase and strip accents/apostrophes, for fuzzy comparisons only."""
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(rf"[{APOS}]", " ", t)


def tokenize(line: str, lang: str = "it") -> list[Token]:
    tokens: list[Token] = []
    for m in WORD_RE.finditer(line):
        start, text = m.start(), m.group()
        pieces = [text]
        if lang in ELISION_LANGS:
            # split after each inner apostrophe: dell'amore -> dell' + amore
            # (from index 2 on, so a leading apostrophe as in 'na stays attached)
            cuts = [i for i in range(2, len(text)) if text[i - 1] in APOS and text[i].isalpha()]
            bounds = [0, *cuts, len(text)]
            pieces = [text[a:b] for a, b in zip(bounds, bounds[1:])]
        offset = start
        for p in pieces:
            tokens.append(Token(len(tokens), offset, offset + len(p), p))
            offset += len(p)
    return tokens


def clean_lyrics(text: str) -> list[str]:
    """Split raw lyrics into non-empty lines, dropping section tags like [Chorus]."""
    lines = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = " ".join(raw.split())
        if not line or SECTION_TAG_RE.match(line):
            continue
        lines.append(line)
    return lines


def base_title(title: str) -> str:
    """'Cose della vita (Can't Stop Thinking of You)' -> 'Cose della vita'."""
    t = re.sub(r"\s*[\(\[].*?[\)\]]", "", title)
    t = re.split(r"\s[-–]\s|:", t)[0]
    return t.strip() or title.strip()


def song_key(artist: str | None, title: str) -> str:
    """Normalized "artist|title" to recognise the same song from different sources."""
    first_artist = re.split(r",|&|\bfeat\.?|\bft\.?|\bx\b", fold(artist or ""))[0]
    return " ".join(first_artist.split()) + "|" + " ".join(fold(base_title(title)).split())


def title_in_lyrics(title: str, lyrics: str) -> bool:
    """True if every significant word of the title appears in the lyrics."""
    words = [w for w in re.findall(r"\w+", fold(base_title(title))) if len(w) >= 3 or w.isdigit()]
    if not words:
        words = re.findall(r"\w+", fold(base_title(title)))
    text_words = set(re.findall(r"\w+", fold(lyrics)))
    return bool(words) and all(w in text_words for w in words)


def word_overlap(a: str, b: str) -> float:
    """Jaccard similarity of the word sets of two texts."""
    sa, sb = set(re.findall(r"\w+", fold(a))), set(re.findall(r"\w+", fold(b)))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


@lru_cache(maxsize=1)
def _detector():
    from lingua import Language, LanguageDetectorBuilder

    langs = [Language.ITALIAN, Language.SPANISH, Language.ENGLISH, Language.GERMAN, Language.FRENCH, Language.PORTUGUESE]
    return LanguageDetectorBuilder.from_languages(*langs).build()


def _iso(language) -> str:
    return language.iso_code_639_1.name.lower()


def detect_language(text: str, min_confidence: float = 0.0) -> str | None:
    """Most likely language, or None if its confidence is below min_confidence."""
    values = _detector().compute_language_confidence_values(text)
    if not values or values[0].value < min_confidence:
        return None
    return _iso(values[0].language)


def line_language(line: str, song_lang: str) -> str:
    """A line keeps the song language unless it is clearly another language.

    Short lines are unreliable to classify, so they always follow the song.
    """
    if len(tokenize(line, song_lang)) < 4:
        return song_lang
    values = _detector().compute_language_confidence_values(line)
    if not values:
        return song_lang
    top = values[0]
    lang = _iso(top.language)
    if lang != song_lang and top.value >= 0.9:
        return lang
    return song_lang


@lru_cache(maxsize=None)
def spacy_model(lang: str):
    """Load the large spaCy model for a language, downloading it on first use.

    Returns None if unavailable: tokens then simply get no lemma/POS.
    """
    name = SPACY_MODELS.get(lang)
    if not name:
        return None
    import spacy

    try:
        return spacy.load(name, disable=["ner"])
    except OSError:
        try:
            from spacy.cli import download

            download(name)
            return spacy.load(name, disable=["ner"])
        except Exception:
            return None


@dataclass(frozen=True)
class Analysis:
    lemma: str | None
    pos: str | None
    morph: str
    dep: str | None       # syntactic role (Universal Dependencies): expl, expl:impers, mark, fixed, obj, …
    head: int | None      # index of the token (in our tokenization) this one depends on


def analyse(line: str, tokens: list[Token], lang: str) -> list[Analysis]:
    """spaCy's view of each token (lemma, word class, morphology, syntax), aligned by character offset."""
    nlp = spacy_model(lang)
    if nlp is None:
        return [Analysis(None, None, "", None, None)] * len(tokens)
    doc = nlp(line)

    def ours(sp) -> int | None:
        return next((i for i, t in enumerate(tokens) if sp.idx < t.end and sp.idx + len(sp.text) > t.start), None)

    result = []
    for tok in tokens:
        match = next((t for t in doc if t.idx < tok.end and t.idx + len(t.text) > tok.start), None)
        if match is None:
            result.append(Analysis(None, None, "", None, None))
        else:
            result.append(Analysis(match.lemma_, match.pos_, str(match.morph), match.dep_, ours(match.head)))
    return result


def annotate(line: str, tokens: list[Token], lang: str) -> list[tuple[str | None, str | None, str]]:
    """(lemma, pos, morphology) for each token, aligned by character offset."""
    return [(a.lemma, a.pos, a.morph) for a in analyse(line, tokens, lang)]


# --- small words: learnt by their role in the sentence (Italian) -----------------

# elided forms share the cards of their full word (c'è and ci sono: both "ci")
ROLE_BASE_IT = {"c'": "ci", "n'": "ne", "s'": "si", "m'": "mi", "t'": "ti", "v'": "vi"}
ROLE_WORDS_IT = {"si", "se", "ci", "ne", "che", "a", "di", "da", "per", "mi", "ti", "vi",
                 "lo", "la", "li", "le", "gli", "l'"}

# role -> (short title, explanation). Written once, checked by hand – no AI involved.
# {verb}: the verb the word belongs to (e.g. "seccarsi"), {head}: its word in the line, {head_meaning}.
ROLES_IT: dict[str, tuple[str, str]] = {
    "si#refl": ("gehört zum Verb (reflexiv)",
                "Teil von **{verb}**{head_meaning}. Im Deutschen oft „sich“ – oft aber gar kein eigenes Wort: "
                "la rosa si è seccata = die Rose ist vertrocknet."),
    "si#man": ("unpersönlich: man",
               "„si“ + Verb in der 3. Person = **man**: si sa = man weiß, si va = man geht."),
    "si#passiv": ("Passiv",
                  "„si“ macht das Verb passiv: si vende = wird verkauft."),
    "se#refl": ("reflexiv (vor lo/la/ne)",
                "Vor lo, la, li, le, ne wird „si“ zu „se“: se ne va = er geht weg ({verb})."),
    "se#wenn": ("wenn / ob",
                "Bindewort: **wenn** (Bedingung) oder **ob**: se ci sto bene = wenn es mir dabei gut geht."),
    "ci#esserci": ("c'è / ci sono = es gibt",
                   "„ci“ + essere = **es gibt, da ist, da sind**: c'è il ricordo = da ist die Erinnerung."),
    "ci#uns": ("uns",
               "Objekt-Pronomen: **uns** (ci vede = er sieht uns, ci dà = er gibt uns)."),
    "ci#verb": ("gehört zum Verb",
                "Teil von **{head}**: oft **da, dort, daran** oder „uns“ (ci penso = ich denke daran, "
                "ci vediamo = wir sehen uns)."),
    "ne#davon": ("davon / darüber / welche",
                 "Ersetzt „di + …“: **davon, darüber, welche** (ne ho due = ich habe zwei davon)."),
    "ne#verb": ("gehört zum Verb",
                "Teil eines festen Verbs mit „ne“ (**{head}**): andarsene = weggehen, fregarsene = egal sein."),
    "che#dass": ("dass",
                 "Bindewort: **dass** (dico che ti amo = ich sage, dass ich dich liebe)."),
    "che#rel": ("der / die / das (Relativsatz)",
                "Leitet einen Nebensatz über ein Wort davor ein: **der, die, das, welche** "
                "(la rosa che mi hai lasciato = die Rose, die du mir gelassen hast)."),
    "che#was": ("was / was für ein / wie",
                "Frage oder Ausruf: **was** (che fai?), **was für ein** (che confusione!), **wie** (che bello!)."),
    "a#richtung": ("zu / nach / in / an",
                   "Richtung, Ort oder Zeit: **zu, nach, in, an, um** (vado a casa = ich gehe nach Hause)."),
    "a#inf": ("zu (vor Infinitiv)",
              "Nach Verben wie cominciare, andare vor einem Infinitiv: **zu** (comincia a cantare = fängt an zu singen)."),
    "di#von": ("von / aus / des",
               "Zugehörigkeit oder Herkunft: **von, aus, des/der** (il ricordo di un giorno = die Erinnerung an einen Tag)."),
    "di#inf": ("zu (vor Infinitiv)",
               "Vor einem Infinitiv: **zu** (ho voglia di cantare = ich habe Lust zu singen)."),
    "da#seit": ("seit / seitdem",
                "Zeit: **seit** (da quando sei partito = seit du gegangen bist)."),
    "da#von": ("von / aus / bei",
               "Herkunft oder Ort: **von, aus, bei** (da me = bei mir)."),
    "per#um_zu": ("um … zu",
                  "Vor einem Infinitiv: **um … zu** (per far confusione = um Verwirrung zu stiften)."),
    "per#fuer": ("für / durch / wegen",
                 "**für** (per te = für dich), **durch**, **wegen**."),
    # mi/ti/vi: spaCy mixes up "mich" and "mir" (and calls "ti amo" reflexive), so one honest role each
    "mi#pron": ("mich / mir", "Objekt-Pronomen: **mich** (wen?) oder **mir** (wem?) – je nach Verb; bei "
                "reflexiven Verben „mich selbst“ (mi hai lasciato = du hast mir gelassen)."),
    "ti#pron": ("dich / dir", "Objekt-Pronomen: **dich** (wen?) oder **dir** (wem?) – je nach Verb; bei "
                "reflexiven Verben „dich selbst“ (ti amo = ich liebe dich)."),
    "vi#pron": ("euch", "Objekt-Pronomen: **euch** (wen? und wem?); bei reflexiven Verben „euch selbst“."),
    "lo#artikel": ("der / das (Artikel)", "Bestimmter Artikel vor s+Konsonant, z, gn …: lo sguardo = der Blick."),
    "lo#akk": ("ihn / es", "Objekt-Pronomen: **ihn, es** (lo faccio = ich mache es)."),
    "la#artikel": ("die (Artikel)", "Bestimmter Artikel, weiblich: **die** (la notte = die Nacht)."),
    "la#akk": ("sie (Objekt)", "Objekt-Pronomen, weiblich: **sie** (la vedo = ich sehe sie)."),
    "l'#artikel": ("der / die / das (Artikel)", "Artikel vor Vokal: l'amore = die Liebe, l'estate = der Sommer."),
    "l'#akk": ("ihn / sie / es (Objekt)", "Objekt-Pronomen vor Vokal: l'ho vista = ich habe sie gesehen."),
    "li#akk": ("sie (Plural)", "Objekt-Pronomen, männlich Plural: **sie**."),
    "le#artikel": ("die (Artikel, Plural)", "Bestimmter Artikel, weiblich Plural: **die** (le canzoni = die Lieder)."),
    "le#akk": ("sie (Plural)", "Objekt-Pronomen, weiblich Plural: **sie**."),
    "le#dat": ("ihr (Dativ)", "Objekt-Pronomen (wem?): **ihr** (le dico = ich sage ihr)."),
    "gli#artikel": ("die (Artikel, Plural)", "Artikel Plural vor Vokal, s+Konsonant, z: gli occhi = die Augen."),
    "gli#dat": ("ihm / ihnen", "Objekt-Pronomen (wem?): **ihm, ihnen** (gli dico = ich sage ihm)."),
}
FIXED_ROLE = ("Teil eines festen Ausdrucks", "Gehört zu **{fixed}** – der Ausdruck wird als Ganzes gelernt.")


def function_role(i: int, tokens: list[Token], ana: list[Analysis], lang: str) -> str | None:
    """Role key ("si#man", "che#dass", …) of a small word in its line, or None if not one of them.

    Rule-based from spaCy's syntax; None also when the role is unclear, so the card stays a plain word.
    """
    if lang != "it":
        return None
    form = tokens[i].form
    base = ROLE_BASE_IT.get(form, form)
    if base not in ROLE_WORDS_IT:
        return None
    a = ana[i]
    dep, pos, morph = a.dep or "", a.pos or "", _morph(a.morph)
    head = ana[a.head] if a.head is not None and a.head != i else None
    head_morph = _morph(head.morph) if head else {}
    head_is_inf = head is not None and head_morph.get("VerbForm") == "Inf"
    if dep == "fixed" or any(x.dep == "fixed" and x.head == i for x in ana):
        return f"{base}#fest"
    if base == "si":
        return {"expl:impers": "si#man", "expl:pass": "si#passiv"}.get(dep, "si#refl")
    if base == "se":
        return "se#wenn" if pos == "SCONJ" or dep == "mark" else "se#refl"
    if base == "ci":
        nxt = tokens[i + 1].form if i + 1 < len(tokens) else ""
        if (head and (head.lemma or "") == "essere") or nxt in ("è", "e'", "sono", "era", "erano", "sarà", "fosse"):
            return "ci#esserci"
        return "ci#uns" if dep in ("obj", "iobj") else "ci#verb"
    if base == "ne":
        return "ne#verb" if dep == "expl" else "ne#davon"
    if base == "che":
        if pos == "SCONJ":
            return "che#dass"
        if pos == "DET" or morph.get("PronType") == "Int":
            return "che#was"
        if pos == "PRON":
            return "che#rel"
        return None
    if base in ("a", "di", "da", "per"):
        if pos != "ADP":
            return None
        if base == "da":
            return "da#seit" if dep == "mark" else "da#von"
        takes_inf = dep == "mark" or head_is_inf
        return {"a": ("a#inf", "a#richtung"), "di": ("di#inf", "di#von"),
                "per": ("per#um_zu", "per#fuer")}[base][0 if takes_inf else 1]
    if base in ("mi", "ti", "vi"):
        return f"{base}#pron" if pos == "PRON" else None
    # lo / la / li / le / gli / l'
    if pos == "DET":
        return f"{base}#artikel" if f"{base}#artikel" in ROLES_IT else None
    if pos == "PRON":
        key = f"{base}#dat" if dep == "iobj" and f"{base}#dat" in ROLES_IT else f"{base}#akk"
        return key if key in ROLES_IT else None
    return None


def role_of_form(form: str) -> tuple[str, str | None]:
    """"si#man" -> ("si", "si#man"); plain words -> (form, None)."""
    if "#" in form:
        return form.split("#", 1)[0], form
    return form, None


def role_info(role: str, verb: str | None = None, head: str | None = None,
              head_meaning: str | None = None, fixed: str | None = None) -> dict:
    """Title and explanation of a role, filled in with the word it belongs to."""
    if role.endswith("#fest"):
        title, text = FIXED_ROLE
    else:
        title, text = ROLES_IT.get(role, ("", ""))
    text = text.format(
        verb=verb or head or "dem Verb", head=head or "dem Verb",
        head_meaning=f" („{head_meaning}“)" if head_meaning else "", fixed=fixed or "einem festen Ausdruck",
    )
    return {"key": role, "title": title, "explain": text}


# --- grammar notes (from spaCy morphology, rule-based) -----------------------

_PERSON = {"1": "1.", "2": "2.", "3": "3."}
_NUMBER = {"Sing": "Singular", "Plur": "Plural"}
# tense of the auxiliary + past participle -> Italian compound tense
_COMPOUND = {
    ("Ind", "Pres"): "Passato prossimo (Perfekt)",
    ("Ind", "Imp"): "Trapassato prossimo (Plusquamperfekt)",
    ("Ind", "Past"): "Trapassato remoto",
    ("Ind", "Fut"): "Futuro anteriore (Futur II)",
    ("Cnd", "Pres"): "Condizionale passato (hätte/wäre …)",
    ("Sub", "Pres"): "Congiuntivo passato",
    ("Sub", "Imp"): "Congiuntivo trapassato",
}
_SIMPLE = {
    ("Ind", "Pres"): "Präsens",
    ("Ind", "Imp"): "Imperfetto (Vergangenheit: war/tat …)",
    ("Ind", "Past"): "Passato remoto (erzählende Vergangenheit)",
    ("Ind", "Fut"): "Futur (wird …)",
    ("Cnd", "Pres"): "Condizionale (würde …)",
    ("Sub", "Pres"): "Congiuntivo Präsens (Möglichkeitsform)",
    ("Sub", "Imp"): "Congiuntivo Imperfekt (wenn … würde/wäre)",
}
_PARTICIPLE_ENDINGS = {"are": "ato", "ere": "uto", "ire": "ito"}


def _morph(morph: str | None) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in (morph or "").split("|") if "=" in kv)


def _person(m: dict[str, str]) -> str:
    if m.get("Person") in _PERSON and m.get("Number") in _NUMBER:
        return f"{_PERSON[m['Person']]} Person {_NUMBER[m['Number']]}"
    return ""


def grammar_note(surface: str, lemma: str, pos: str | None, morph: str | None,
                 before: list[tuple[str, str | None, str | None, str | None]], lang: str) -> str:
    """Tense/form of a verb, e.g. "Partizip Perfekt von lasciare (-are → -ato) · mit „hai“ = Passato prossimo".

    before: (surface, spacy_lemma, pos, morph) of the preceding tokens in the line.
    Italian only; other languages get no note.
    """
    if lang != "it":
        return ""
    m = _morph(morph)
    form = m.get("VerbForm")
    cl = split_clitic(surface, lang)
    # pronouns attach only to imperatives, infinitives, gerunds and participles
    # (spaCy often misses these forms: "Stringimi" is not even tagged as a verb)
    if cl and not cl.verb.endswith(("re", "ndo")) and form != "Part":
        return "Imperativ (Aufforderung)"
    if pos not in ("VERB", "AUX"):
        return ""
    if form == "Inf":
        return "Infinitiv (Grundform)"
    if form == "Ger":
        return "Gerundio (-ando/-endo = „…end“, dabei zu …)"
    if form == "Part" and m.get("Tense") == "Past":
        parts = [f"Partizip Perfekt von {lemma}"]
        ending = _PARTICIPLE_ENDINGS.get(lemma[-3:]) if lemma else None
        if ending and normalize_form(surface)[:-1].endswith(ending[:-1]):
            parts[0] += f" (-{lemma[-3:]} → -{ending})"
        elif lemma and lemma.endswith("re"):
            parts[0] += " (unregelmäßig)"
        for b_surface, b_lemma, b_pos, b_morph in reversed(before[-3:]):
            aux = (b_lemma or "").lower()
            if aux not in ("avere", "essere"):
                aux = dictionary_lemma(b_surface, lang) or aux  # spaCy: "son" -> "son"
            if b_pos in ("AUX", "VERB") and aux in ("avere", "essere"):
                bm = _morph(b_morph)
                tense = _COMPOUND.get((bm.get("Mood"), bm.get("Tense")))
                if tense:
                    parts.append(f"mit „{b_surface}“ = {tense}")
                break
        return " · ".join(parts)
    if form == "Fin":
        if m.get("Mood") == "Imp":
            return "Imperativ (Aufforderung)"
        tense = _SIMPLE.get((m.get("Mood"), m.get("Tense")))
        if not tense:
            return ""
        person = _person(m)
        return f"{tense}{', ' + person if person else ''}"
    return ""



MAX_EXPRESSION_WORDS = 4


def is_compositional(meaning: str, word_meanings: list[str]) -> bool:
    """True if the expression means no more than its words: every word's meaning is already in it.

    "con amore = mit Liebe" (con = mit, amore = Liebe) is compositional and not worth a note;
    "intorno a me = um mich herum" (a = zu) is not.
    """
    have = set(re.findall(r"\w+", fold(meaning)))
    for m in word_meanings:
        words = re.findall(r"\w+", fold(m))
        if words and not any(w in have for w in words):
            return False
    return True


ARTICLES = {"DET"}


def match_expressions(
    line: str,
    tokens: list[Token],
    lang: str,
    found: list[tuple[str, str]],
    meanings: list[str] | None = None,
    pos: list[str | None] | None = None,
) -> dict[int, str]:
    """Token index -> "expression = meaning" for proposed expressions that really stand in the line.

    Only 2-4 consecutive words count; anything else (whole lines, invented words) is dropped,
    and so is an expression that just adds up its words' meanings (see is_compositional).
    """
    forms = [t.form for t in tokens]
    result: dict[int, str] = {}
    for expression, meaning in found:
        want = [t.form for t in tokenize(expression, lang)]
        if not meaning or not 2 <= len(want) <= MAX_EXPRESSION_WORDS:
            continue
        for i in range(len(forms) - len(want) + 1):
            if forms[i:i + len(want)] == want:
                span = range(i, i + len(want))
                if meanings is not None:
                    own = [meanings[j] for j in span if not pos or pos[j] not in ARTICLES]
                    if is_compositional(meaning, own):
                        break
                shown = line[tokens[i].start:tokens[i + len(want) - 1].end]
                for j in range(i, i + len(want)):
                    result.setdefault(j, f"{shown} = {meaning}")
                break
    return result
