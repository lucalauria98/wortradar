"""Referenzwerte (Golden) für build_words/translate_song: aus dem Stand VOR dem Bündeln der Abfragen erzeugt,
mit dem selbst geschriebenen Beispieltext unten und den Test-Übersetzungen aus fake_llm()."""

LYRICS = "La rosa si è ormai seccata\nE corre corre si sa\nDico che ti amo\nE corre corre si sa"

OCC = [(0, 0, 'La', 'la#artikel', 0, 2, 'il', 'DET', 'Definite=Def|Gender=Fem|Number=Sing|PronType=Art', 'la#artikel', 1),
 (0, 1, 'rosa', 'rosa', 3, 7, 'rosa', 'NOUN', 'Gender=Fem|Number=Sing', '', 5),
 (0, 2, 'si', 'si#refl', 8, 10, 'si', 'PRON', 'Clitic=Yes|Person=3|PronType=Prs', 'si#refl', 5),
 (0, 3, 'è', 'è', 11, 12, 'essere', 'AUX', 'Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin', '', 5),
 (0, 4, 'ormai', 'ormai', 13, 18, 'ormai', 'ADV', '', '', 5),
 (0, 5, 'seccata', 'seccata', 19, 26, 'seccare', 'ADJ', 'Gender=Fem|Number=Sing', '', 5),
 (1, 0, 'E', 'e', 0, 1, 'e', 'CCONJ', '', '', 1),
 (1, 1, 'corre', 'corre', 2, 7, 'correre', 'VERB', 'Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin', '', 1),
 (1, 2, 'corre', 'corre', 8, 13, 'correre', 'VERB', 'Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin', '', 1),
 (1, 3, 'si', 'si#man', 14, 16, 'si', 'PRON', 'Clitic=Yes|Person=3|PronType=Prs', 'si#man', 4),
 (1, 4, 'sa', 'sa', 17, 19, 'sapere', 'VERB', 'Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin', '', 1),
 (2, 0, 'Dico', 'dico', 0, 4, 'Dico', 'VERB', 'Mood=Ind|Number=Sing|Person=1|Tense=Pres|VerbForm=Fin', '', 0),
 (2, 1, 'che', 'che#dass', 5, 8, 'che', 'SCONJ', '', 'che#dass', 3),
 (2, 2, 'ti', 'ti#pron', 9, 11, 'ti', 'PRON', 'Clitic=Yes|Number=Sing|Person=2|PronType=Prs', 'ti#pron', 3),
 (2, 3, 'amo', 'amo', 12, 15, 'amare', 'VERB', 'Mood=Ind|Number=Sing|Person=1|Tense=Pres|VerbForm=Fin', '', 0),
 (3, 0, 'E', 'e', 0, 1, 'e', 'CCONJ', '', '', 1),
 (3, 1, 'corre', 'corre', 2, 7, 'correre', 'VERB', 'Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin', '', 1),
 (3, 2, 'corre', 'corre', 8, 13, 'correre', 'VERB', 'Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin', '', 1),
 (3, 3, 'si', 'si#man', 14, 16, 'si', 'PRON', 'Clitic=Yes|Person=3|PronType=Prs', 'si#man', 4),
 (3, 4, 'sa', 'sa', 17, 19, 'sapere', 'VERB', 'Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin', '', 1)]

OT = [(0, 0, 'de', 'm:La', 'il', '', None, 'llm'),
 (0, 1, 'de', 'm:rosa', 'roso', '', None, 'llm'),
 (0, 2, 'de', 'm:si', 'si', '', None, 'llm'),
 (0, 3, 'de', 'm:è', 'essere', '', None, 'llm'),
 (0, 4, 'de', 'm:ormai', 'ormai', '', None, 'llm'),
 (0, 5, 'de', 'vertrocknet', 'seccare', '', None, 'llm'),
 (1, 0, 'de', 'm:E', 'e', '', None, 'llm'),
 (1, 1, 'de', 'm:corre', 'correre', '', None, 'llm'),
 (1, 2, 'de', 'm:corre', 'correre', '', None, 'llm'),
 (1, 3, 'de', 'm:si', 'si', '', None, 'llm'),
 (1, 4, 'de', 'm:sa', 'sapere', '', None, 'llm'),
 (2, 0, 'de', 'm:Dico', 'dire', '', None, 'llm'),
 (2, 1, 'de', 'm:che', 'che', '', None, 'llm'),
 (2, 2, 'de', 'm:ti', 'ti', '', None, 'llm'),
 (2, 3, 'de', 'm:amo', 'amare', '', None, 'llm'),
 (3, 0, 'de', 'm:E', 'e', '', None, 'llm'),
 (3, 1, 'de', 'm:corre', 'correre', '', None, 'llm'),
 (3, 2, 'de', 'm:corre', 'correre', '', None, 'llm'),
 (3, 3, 'de', 'm:si', 'si', '', None, 'llm'),
 (3, 4, 'de', 'm:sa', 'sapere', '', None, 'llm')]

LT = [(0, 'de', 'x', 'llm'), (1, 'de', 'x', 'llm'), (2, 'de', 'x', 'llm'), (3, 'de', 'x', 'llm')]

CARDS = [('amo', 'de'),
 ('che#dass', 'de'),
 ('corre', 'de'),
 ('dico', 'de'),
 ('e', 'de'),
 ('la#artikel', 'de'),
 ('ormai', 'de'),
 ('rosa', 'de'),
 ('sa', 'de'),
 ('seccata', 'de'),
 ('si#man', 'de'),
 ('si#refl', 'de'),
 ('ti#pron', 'de'),
 ('è', 'de')]

WORDS = [('it', 'amo'),
 ('it', 'che#dass'),
 ('it', 'corre'),
 ('it', 'dico'),
 ('it', 'e'),
 ('it', 'la#artikel'),
 ('it', 'ormai'),
 ('it', 'rosa'),
 ('it', 'sa'),
 ('it', 'seccata'),
 ('it', 'si#man'),
 ('it', 'si#refl'),
 ('it', 'ti#pron'),
 ('it', 'è')]

ST = [('ready', None, 'it')]

STT = [('de', 'done')]
