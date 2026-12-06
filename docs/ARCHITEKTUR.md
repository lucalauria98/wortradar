# WortRadar 2 – Architektur (Stand 06.12.2026, umgesetzt auf Branch `v2`)

Zusammenführung von **wortradar** (EN, Texte/PDF/Untertitel, Wortschatztest, Abdeckung),
**SONGS2ANKI** (IT, Songs per Link, Lyrics-Suche, Kontextübersetzung) und
**personalLexikon** (Idee: persönlicher Wortschatz) zu einer App.

Kernsatz: *Text rein → Wörter → mit meinem Wortschatz vergleichen → die Wörter lernen, die mir fehlen.*

## 1. Entscheidungen (festgelegt)

| | Entscheidung |
|---|---|
| Name / Repo | **WortRadar**, bestehendes Repo `lucalauria98/wortradar` |
| Speicher | **Nur Supabase** (Postgres + Auth + Row Level Security). Kein SQLite-Pfad mehr |
| Sprachen | Sprachneutraler Kern; Start mit **EN** und **IT** (je ein Sprachmodul), weitere als Plugin |
| Vorgehen | Plan → Review → Umbau auf Branch `v2`; `main` bleibt öffentlich lauffähig bis zum Umschalten |

## 2. Entscheidungen bei der Umsetzung

1. **Songtexte & Urheberrecht.** Die Lyrics-Suche bleibt (Funktion von SONGS2ANKI). Der Katalog ist
   gemeinsam (einmal übersetzen), aber `songs/api._song` liefert einen Song nur aus, wenn er in einer
   eigenen Sammlung liegt (RLS auf `playlist_songs`). Kein öffentliches Lyrics-Verzeichnis.
2. **Frontend.** Beide Oberflächen bleiben vorerst: Texte als Jinja-Seiten, Songs als JSON-API +
   Vanilla JS unter `/songs`. Gemeinsamer Login über die Session, gemeinsame Navigation.
   Langfristig: alles als JSON-API.
3. **Zwei Schemas.** `public` (Texte, Lexikon) und `songs` (Songs) – beide Apps hatten eine Tabelle `lines`.
4. **Nutzertrennung per RLS** für Songs und Lexikon: Rolle `wortradar_app` ohne BYPASSRLS, Sitzungsvariable
   `app.user_id`, Worker mit `app.worker = 1`. Der Texte-Bereich filtert weiter selbst per `user_id`.
5. **KI nur mit offenen Modellen**: Groq (gpt-oss), Ollama, eigener OpenAI-kompatibler Anbieter.
   Eigene Adressen nur lokal (SSRF-Schutz).

## 3. Module (Zielbild; umgesetzt ist `core/`, `songs/`, `lexikon/`, `web/`, `tools/`)

```
wortradar/
  core/
    lang/            Sprachmodule: en.py, it.py – Tokenizer, Grundform, Klitika, Pseudowörter
    tokenize.py      sprachneutrale Schnittstelle (aus SONGS2ANKI textproc: Tokenizer entscheidet, spaCy annotiert nur)
    vocab_model.py   Wortschatztest + Frequenzkurve (wortradar, je Sprache kalibriert)
    coverage.py      Abdeckung, Zeilen-Ampel, „Freischalt-Wörter“ (wortradar)
    srs.py           FSRS – eine Karte pro (Wort, Zielsprache), gilt für alle Quellen (SONGS2ANKI-Prinzip)
    translate.py     LLM-Anbieter: Groq / Gemini / Claude / Ollama, Tagesbudget (SONGS2ANKI) + Wörterbuch (wortradar)
  sources/
    text.py          Einfügen, TXT, PDF, EPUB, SRT, LRC (wortradar importers)
    songs.py         Links, Suche, ISRC, Katalog (SONGS2ANKI sources + pipeline)
    lyrics.py        Lyrics-Suche – je nach Entscheidung 2.1
  lexikon/           „Mein Lexikon“: bekannte Wörter ansehen, importieren, exportieren (Idee personalLexikon)
  api/               FastAPI-Routen /api/...
  web/               Oberfläche (Vanilla JS)
  worker.py          Hintergrund-Pipeline (Import → Wörter → Übersetzung)
  supabase/          migrations/*.sql inkl. RLS
  tests/             aus SONGS2ANKI übernommen + neue für EN
```

## 4. Datenmodell (Supabase)

Gemeinsam (lesbar für alle, schreibbar nur Server):
- `words (id, lang, lemma, zipf)` – ein Eintrag pro Grundform und Sprache
- `translations (word_id, target_lang, text, source)` – Wörterbuch- oder LLM-Übersetzung, Cache
- `songs (id, title, artist, isrc, match_key, lang)` – nur Metadaten

Pro Nutzer (RLS: `user_id = auth.uid()`):
- `sources (id, user_id, kind[text|song|pdf|srt…], title, lang, song_id?)`
- `lines (id, source_id, idx, text, t_start?)`
- `occurrences (id, line_id, word_id, char_start, char_end, surface)`
- `knowledge (user_id, word_id, status[bekannt|unbekannt|lernen], p_known)` ← „Mein Lexikon“
- `cards (user_id, word_id, target_lang)`, `card_states (… fsrs_json)`, `reviews (…)`
- `vocab_tests (user_id, lang, params_json)`, `llm_usage (user_id, day, tokens, requests)`

## 5. Ablauf

```
Quelle (Text | Datei | Song-Link)
  → Zeilen  → Tokenizer (Sprachmodul) → Grundformen → words/occurrences
  → Abdeckung gegen knowledge + Wortschatzkurve  → „Du verstehst 91 %, diese 14 Wörter fehlen“
  → Übersetzung: Wörterbuch → Cache → LLM im Kontext der Zeile
  → Karten (FSRS) → Lernen → knowledge wird aktualisiert → Abdeckung aller Quellen steigt
```

## 6. Umbau in Schritten (jeder Schritt lauffähig, mit Tests)

1. Branch `v2`, SONGS2ANKI-Tests als Sicherheitsnetz übernehmen
2. Supabase-Migrationen + RLS, Verbindung, Login
3. Sprachneutraler Kern: `core/lang/it.py` (aus SONGS2ANKI), `core/lang/en.py` (aus wortradar nlp)
4. Quelle Text/Datei (wortradar) auf neues Modell
5. Wortschatztest + Abdeckung je Sprache
6. Quelle Songs (SONGS2ANKI) – nach Entscheidung 2.1
7. Lernen (FSRS) quellenübergreifend, „Mein Lexikon“
8. Oberfläche, Screenshots, README mit „Entscheidungen“, LICENSE
9. `v2` → `main`, Streamlit entfernen, SONGS2ANKI und personalLexikon archivieren

## 7. Pre-Mortem

| Risiko | Gegenmaßnahme |
|---|---|
| Umbau halbfertig, wenn Recruiter schauen | `main` bleibt bis Schritt 9 unverändert |
| Zwei Datenmodelle kollidieren | Neues Modell oben; alte Daten nur per Import-Skript |
| Lyrics → Abmahnung | Entscheidung 2.1 vor Schritt 6 |
| Groq-Gratisgrenze bei mehreren Nutzern | Budget pro Nutzer + globale Sperre (aus SONGS2ANKI) |
| Supabase-Gratisprojekt pausiert nach Inaktivität | Health-Check; in README erwähnen |
| Secrets in Git | `.env` in `.gitignore`, Key-Scan vor jedem Push |
