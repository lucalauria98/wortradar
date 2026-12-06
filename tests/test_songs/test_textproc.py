from songs.textproc import base_title, choose_lemma, clean_lyrics, form_note, title_in_lyrics, tokenize


def surfaces(line, lang="it"):
    return [t.surface for t in tokenize(line, lang)]


def test_elision_splits_article_from_noun():
    assert surfaces("l'amore dell'estate, c'è") == ["l'", "amore", "dell'", "estate", "c'", "è"]


def test_apocope_and_neapolitan_forms_stay_whole():
    assert surfaces("Tu vuò fà l'americano, 'na vita un po'") == ["Tu", "vuò", "fà", "l'", "americano", "'na", "vita", "un", "po'"]


def test_attached_pronouns_stay_one_word():
    assert surfaces("amarti, stringimi, daglielo") == ["amarti", "stringimi", "daglielo"]


def test_english_contractions_are_not_split():
    assert surfaces("Can't stop thinking of you", "en") == ["Can't", "stop", "thinking", "of", "you"]


def test_numbers_and_punctuation_are_not_words():
    assert surfaces("Insieme: 1992 — sì!") == ["Insieme", "sì"]


def test_curly_apostrophe_normalizes_to_same_form():
    a, b = tokenize("l’amore")[0], tokenize("l'amore")[0]
    assert a.form == b.form == "l'"


def test_offsets_reproduce_surface():
    line = "Cerco l'estate tutto l'anno"
    for t in tokenize(line):
        assert line[t.start:t.end] == t.surface


def test_clean_lyrics_drops_section_tags_and_blank_lines():
    assert clean_lyrics("[Chorus]\r\nGloria\n\n  manchi  tu\n(Rit.)\n") == ["Gloria", "manchi tu"]


def test_base_title():
    assert base_title("Cose della vita (Can't Stop Thinking of You)") == "Cose della vita"
    assert base_title("Insieme: 1992") == "Insieme"


def test_title_check_rejects_wrong_language_version():
    # YouTube Music returned the Spanish version for "Con te partirò"
    assert not title_in_lyrics("Con te partiro", "Cuando vivo solo sueño un horizonte falto de palabras")


def test_title_check_rejects_other_song():
    # ... and the lyrics of "Drive" for "Piccolo amore"
    assert not title_in_lyrics("Piccolo amore", "Who's gonna tell you when it's too late?")


def test_title_check_ignores_accents_and_apostrophes():
    assert title_in_lyrics("Felicita'", "Felicità, è tenersi per mano")
    assert title_in_lyrics("Laura non c'è", "Laura non c'è, è andata via")


def test_truncated_forms_get_a_note():
    assert form_note("cuor", "cuore", "NOUN", "it", "de") == "Kurzform von cuore"
    assert form_note("passeggiar", "passeggiare", "VERB", "it", "de") == "Kurzform von passeggiare"
    assert form_note("un", "uno", "DET", "it", "de") == ""  # articles are not flagged
    assert form_note("amore", "amore", "NOUN", "it", "de") == ""


def test_lemma_from_spacy_for_function_words_from_dictionary_otherwise():
    assert choose_lemma("e", "CCONJ", "e", "it") == "e"
    assert choose_lemma("di il", "ADP", "dei", "it") == "di + il"
    assert choose_lemma("scrivare", "VERB", "scrivi", "it") == "scrivere"  # spaCy invents "scrivare"
    assert choose_lemma("piaciere", "VERB", "piaciuti", "it") == "piacere"
    assert choose_lemma("lacrima", "NOUN", "lacrima", "it") == "lacrima"  # not the verb "lacrimare"


def test_attached_pronouns_are_split_for_the_lemma():
    assert choose_lemma("aspettami", "VERB", "Aspettami", "it") == "aspettare"
    assert choose_lemma("stringimi", "VERB", "stringimi", "it") == "stringere"
    assert choose_lemma("amare ti", "VERB", "amarti", "it") == "amare"
    assert choose_lemma("fàre", "VERB", "fà", "it") == "fà"  # dialect: keep the form, never invent a word


def test_reflexive_infinitive_keeps_si():
    assert choose_lemma("allontanarsi", "VERB", "Allontanarsi", "it") == "allontanarsi"
    assert form_note("Allontanarsi", "allontanarsi", "VERB", "it", "de") == "allontanare + si"


def test_attached_pronouns_are_explained():
    assert form_note("Stringimi", "stringere", "VERB", "it", "de") == "stringi + mi"
    assert form_note("stammi", "stare", "VERB", "it", "de") == "sta + mi"
    assert form_note("amarti", "amare", "VERB", "it", "de") == "amare + ti"
    assert form_note("parla", "parlare", "VERB", "it", "de") == ""  # a normal verb form


def grammar(line, word):
    from songs.textproc import annotate, grammar_note

    tokens = tokenize(line, "it")
    before = []
    for tok, (lemma, pos, morph) in zip(tokens, annotate(line, tokens, "it")):
        if tok.surface == word:
            return grammar_note(tok.surface, choose_lemma(lemma, pos, tok.surface, "it"), pos, morph, before, "it")
        before.append((tok.surface, lemma, pos, morph))


def test_past_participle_with_auxiliary_is_passato_prossimo():
    note = grammar("La rosa che mi hai lasciato", "lasciato")
    assert note.startswith("Partizip Perfekt von lasciare (-are → -ato)")
    assert "mit „hai“ = Passato prossimo" in note
    assert "Passato prossimo" in grammar("E di uomini che ti son piaciuti", "piaciuti")


def test_tenses_and_imperatives():
    assert grammar("Il tempo passerà", "passerà").startswith("Futur")
    assert grammar("Com'era bello", "era").startswith("Imperfetto")
    assert grammar("Stringimi forte", "Stringimi").startswith("Imperativ")
    assert grammar("cantando", "cantando").startswith("Gerundio")
    assert grammar("Il tempo passerà", "tempo") == ""  # nouns get no grammar note


def test_expressions_must_stand_in_the_line():
    from songs.textproc import match_expressions

    line = "Intorno a me c'è il ricordo"
    tokens = tokenize(line, "it")
    found = [("Intorno a me", "um mich herum"), ("a causa di", "wegen"), (line, "ganze Zeile")]
    result = match_expressions(line, tokens, "it", found)
    assert result == {0: "Intorno a me = um mich herum", 1: "Intorno a me = um mich herum", 2: "Intorno a me = um mich herum"}


def test_compositional_expressions_are_dropped():
    from songs.textproc import is_compositional

    assert is_compositional("mit Liebe", ["mit", "Liebe"])
    assert is_compositional("Die Zeit wird vergehen", ["Zeit", "vergehen wird"])
    assert not is_compositional("um mich herum", ["um", "zu", "mich"])
    assert not is_compositional("Was geht dich das an?", ["Was", "dich", "das", "kümmert"])
    assert not is_compositional("Ich hab dich sehr lieb", ["dich", "will", "so", "gut"])
