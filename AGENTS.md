# AGENTS.md — Projektkontext WortRadar

> Wird von Coding-Agents (Claude Code, Codex …) beim Start gelesen. Aktueller Stand: `STATUS.md`.
> Sprache mit dem Nutzer: **Deutsch**. Nutzer: Luca („Maestro"), macOS, VS Code, Python.

## Was ist WortRadar?

Eine Sprachlern-App: Texte und Songs werden in Wörter zerlegt, mit dem geschätzten Wortschatz des
Nutzers verglichen („Coverage"), fehlende Wörter werden mit FSRS gelernt. Seit 06.12.2026 sind drei
Apps zusammengeführt (Branch `v2`):

| Bereich | früher | Code |
|---|---|---|
| Texte (Englisch) | wortradar | `core/`, `web/main.py`, `web/extras.py` |
| Songs (Italienisch, mehrsprachig angelegt) | SONGS2ANKI | `songs/` (JSON-API + Oberfläche unter `/songs`) |
| Mein Lexikon | personalLexikon | `lexikon/`, `web/lexikon_routes.py` |

Welche alte Funktion wo steckt: `docs/FUNKTIONEN.md`. Architektur: `docs/ARCHITEKTUR.md`.

## Designentscheidungen (vom Nutzer bestätigt, NICHT ändern ohne Rückfrage)

1. **Keine Funktion der drei Ursprungs-Apps darf verloren gehen** (Nutzer, 06.12.2026).
2. **Speicher nur Supabase/Postgres** (Nutzer, 06.12.2026). Kein SQLite mehr. Alte Daten: `tools/import_sqlite.py`.
3. **Urheberrecht:** Songtexte werden automatisch gesucht (Funktion von SONGS2ANKI), jeder sieht nur Songs
   seiner eigenen Sammlungen (`songs/api._song`). Das reicht nur für **private Nutzung**. Vor einer Öffnung für
   andere: Lyrics + Zeilenübersetzungen pro Nutzer statt im Katalog (siehe docs/research/recht-und-datenschutz.md).
   Lyrics nie ins Git, auch nicht in Tests. (Früher galt: gar kein automatischer Download – mit der
   Zusammenführung auf Wunsch des Nutzers geändert.)
4. **Nur offene KI-Modelle** (Nutzer, 06.12.2026): Groq mit gpt-oss, Ollama lokal, eigener OpenAI-kompatibler
   Anbieter. Keine Gemini/Claude/OpenAI-Modelle.
5. **Pro Dokument ein Deck**, verfügbar als Liste und als Flip-Übung.
6. **Unlock-Mechanik** („Lerne N Wörter → Dokument erreicht 98 %") ist Kernfeature.

## Wissenschaftliche Grundlage (knapp)

- **Lexical Coverage** (Paul Nation): ~98% bekannte Wörter = komfortables
  Verstehen, ~95% = machbar, darunter frustrierend. Die Schwellen TARGET_COMFORT
  und TARGET_OK in `core/coverage.py` bilden das ab.
- **Wortschatzschätzung** per Yes/No-Vocabulary-Test (Meara/LexTALE-Ansatz):
  logistische Kurve `P(bekannt | Zipf-Frequenz) = g + (1-g)·sigmoid(a·(z-b))`.
  Pseudowörter messen die Rate-Quote `g` und korrigieren sie heraus.
- **Spaced Repetition**: FSRS v6 (moderner Anki-Nachfolger).

## Architektur / Datenmodell

- `core/pg.py` – gemeinsame Postgres-Schicht: eine Verbindung pro Thread und Bereich, übersetzt
  SQLite-Schreibweise (`?`, `INSERT OR IGNORE`), meldet `app.user_id`/`app.worker` an die Datenbank.
- Schema `public`: Texte (`documents, lines, lemmas, tokens, knowledge, dictionary, test_answers, meta`),
  `lexikon`. Schema `songs`: alles aus SONGS2ANKI. Migrationen: `supabase/migrations`.
- RLS: Rolle `wortradar_app` (ohne BYPASSRLS). Pro Nutzer: `songs.playlists, playlist_songs, card_states,
  reviews, settings`, `public.lexikon`. Gemeinsam: Song-Katalog, Wörter, Karten, Übersetzungen, Lemmata,
  Wörterbuch. Der Texte-Bereich filtert zusätzlich selbst per `user_id` (`core/db._uid()`).

### Kernlogik der Coverage

- Funktionswörter (the, of, …) und Eigennamen zählen als bekannt (p=1).
- Pro Inhaltslemma: `effective_p(status, zipf)` — expliziter Status schlägt den
  Frequenz-Prior (known/ignored→1, unknown→0, learning→0.5, NULL→Kurvenwert).
- Coverage = Σp / N über alle Tokens.
- Zeilen-Ampel über erwartete unbekannte Wörter pro Zeile:
  grün <0.25, gelb <1.25, sonst rot.
- Eine Vokabel = EINE FSRS-Karte über alle Dokumente. Ab Stabilität ≥ 21 Tage
  graduiert sie automatisch zu status "known" und hebt sofort die Coverage
  aller Texte.
- **Wortfarben im Text-Tab sind BINÄR** (`word_known()` in web/main.py): grün
  (CSS-Klasse `w known`) = kenne ich, rot (`w unknown`) = kenne ich nicht.
  Getönte Boxen (`.w.known`/`.w.unknown` in `web/static/style.css`), Klassennamen
  müssen zu `document.html` und `setKnown()` in `app.js` passen.
  Regel: status known/ignored→grün, unknown/learning→rot,
  sonst Prior p ≥ 0.5 → grün, sonst rot. (Bewusst KEIN gelb/blau mehr — der
  Nutzer wollte „entweder ich kenne ein Wort oder nicht".) Die Deck-Schwelle
  in `deck_rows()` nutzt dieselbe 0.5-Grenze, damit Text und Deck konsistent
  sind.
- **Wörter anklicken** (Text-Ansicht, `web/static/app.js`): EIN Klick
  dreht die Farbe um (grün→rot setzt status „unknown" = landet im Deck;
  rot→grün setzt „known"). Die Komponente meldet die aktuell sichtbare Farbe
  als `was_known` mit; Der Server setzt das Gegenteil. JEDES Wort hat eine `lemma_id` und ist
  klickbar — Inhalts-, Funktions- UND Eigennamen (pipeline vergibt jetzt auch
  für `kind="proper"` eine lemma_id). Vom Nutzer markierte Funktions-/Eigennamen
  erscheinen über `db.doc_marked_function_lemmas()` (kind IN function,proper)
  additiv im Deck, ohne die Coverage zu verändern (Coverage liest nur
  doc_lemma_summary = kind='content').
- **Markieren von Passagen** (`web/static/app.js`): Wort/Passage mit der Maus
  markieren → schwebender „❓ kenne ich nicht"-Knopf (`.markbtn`) erscheint
  daneben. Klick sendet `{action:"mark", lemma_ids:[…]}`; Python setzt alle per
  `set_status_bulk(..., "unknown")`. Die Komponente sammelt die Spans per
  `getSelection().containsNode()`. (Gilt für ALT importierte Docs nur nach
  Re-Import — dort hatten Eigennamen noch keine lemma_id.)
- **Decks/Lernen pro Song**: Deck-Liste und Flip-Übung sind je `doc_id`
  gefiltert. „Lernen" (`/learn`) bietet ein Dropdown pro Song
  (`db.due_counts_by_doc()`) plus optional „alle gemischt". Die FSRS-KARTE
  bleibt aber global (eine Vokabel = eine Karte über alle Songs).

### Verbindungen & Geschwindigkeit (Runde 2, 2026-12-07)

- **Grün-Regel** (`core/coverage.is_green`, `GREEN_P = 0.5`) ist die EINE Quelle dafür, was als „grün = kenne ich“
  gilt. Text-Ansicht, Deck, Quiz, Unlocks, „Wörter bis 98 %“ und die Top-Wörter nutzen sie: **ein grünes Wort wird nie
  einzeln abgefragt oder zum Lernen vorgeschlagen.** Die Coverage-Prozentzahl (Σp/N) bleibt davon unberührt.
  Ein Klick färbt ALLE Vorkommen des Wortes (`setKnown` in `app.js`, Server setzt den gewünschten Zustand).
- `core/pg.py`: prozessweite Verbindungs-Registry (Verbindungen überleben das Thread-Ende von AnyIO), Lese-Abfragen
  werden nach Verbindungsabbruch einmal wiederholt, Setup in einem Roundtrip. `core/db.py` (Texte): autocommit,
  Mehrfach-Schreibvorgänge mit `get_tx()`. Texte-Tabellen haben RLS ohne Policies für `wortradar_app` →
  `core/db.py` NIE auf `pg.connection()` umstellen.
- Maßstab für Geschwindigkeit ist die **Abfragezahl pro Seite** (`WR_PROFILE=1`, `core/profiling.py`), nicht
  Millisekunden. Neue Seiten/Listen: Abfragen bündeln (`= ANY(?)`, `doc_stats_many`), nichts pro Zeile/Dokument/Wort
  einzeln laden. Tests prüfen das (`tests/test_texte/test_abfragen_buendeln.py`, `tests/test_songs/test_buendeln.py`).
- Caches (in Tests über `tests/conftest.clear_caches()` geleert): Modell 60 s pro Nutzer, Wort-Pool, Wörterbuchgröße
  10 min, `llm_available` 30 s, Song-Modellwahl 60 s. Wer Werte ändert, die dahinter stecken, muss den Cache leeren
  (`vm.save_model`, `db.dict_size_invalidate`, `translate.config_reset`).
- Bibliothek (`/`) zeigt Texte UND Songs (`songs/library.py`); Titel/Interpret eigener Texte sind bearbeitbar.
- Admin: `/admin` (`web/admin_routes.py`, `ADMIN_EMAILS`), Song-Modelle in `songs.app_config`.
- Entwicklung läuft **lokal** (Homebrew-Postgres, DBs `wortradar`/`wr_dev`/`wr_test*`), Daten per
  `tools/sync_db.py` – siehe `docs/ENTWICKLUNG.md`. Neue Tabellen auch in `tools/sync_db.TABLES` eintragen.

## Stolperfallen

1. **Supabase: Session pooler**, nicht Transaction pooler (Sitzungsvariablen).
2. **SQLite-Reste:** neuer SQL-Code direkt in Postgres schreiben. `GROUP BY` mit „nackten" Spalten,
   `printf`, `INSERT OR REPLACE`, `UPDATE OR IGNORE` gehen nicht (wurden beim Umzug ersetzt).
3. **Zwei NLP-Engines** in `core/nlp.py` (spaCy `en_core_web_sm` + Fallback) mit identischem Interface.
   Italienisch: `it_core_news_lg` + `spacy-lookups-data` (songs/textproc.py).
4. **Kontextvariablen & Threads:** Nutzer wird in einem *async* Dependency gesetzt (`songs/api._nutzer`),
   damit synchrone Endpunkte ihn erben. Worker-Thread: `pg.mark_worker_thread()`.
5. **Deutsche Anführungszeichen in f-Strings:** typografische „…" verwenden.

## Setup & Tests

```bash
pip install -r requirements.txt
python -m spacy download en_core_web_sm && python -m spacy download it_core_news_lg
python -m web                                   # App
DATABASE_URL=postgresql://…/wr_test pytest -q   # Tests gegen leeres Test-Postgres (nie Produktion!)
```

## Verhaltenshinweise

- Auf Deutsch antworten. Vor Änderungen an Coverage-Mathematik oder Datenmodell kurz Rücksprache.
- Nach jeder Arbeitssitzung `STATUS.md` aktualisieren.
