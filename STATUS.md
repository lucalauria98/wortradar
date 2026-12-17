# Stand (2026-12-07)
- Funktioniert: Zusammenführung wortradar + SONGS2ANKI + personalLexikon auf Branch `v2`. Eine FastAPI-App
  (`python -m web`), nur Supabase/Postgres mit RLS, alle Funktionen übernommen (`docs/FUNKTIONEN.md`),
  KI nur offene Modelle.
- In Arbeit: 12 UX-Feedback-Punkte von Luca nach dem ersten Ausprobieren von v2 (Plan:
  `.claude/plans/tingly-bubbling-popcorn-of-dfbc4dd8-34a4-4ad6-a8be-b34444a993ae.md`). Code für
  Phase 1–5, 7, 8 geschrieben, **aber noch NICHT gegen eine echte Datenbank getestet** (siehe unten) –
  kein `.env`/DATABASE_URL in dieser Session verfügbar.

# Woran gerade gearbeitet wird
Umgesetzt (ungetestet, siehe "Exakter nächster Schritt"):
- **Nav/Struktur:** Songs-SPA (`songs/static/index.html`) hat jetzt die gleiche Tabbar wie der Rest
  (war komplett ohne Nav). `/einstellungen` ist jetzt verlinkt ("⚙️ Profil" in `base.html`-Nav).
  "Import" + "Songs" zu einem Einstieg "➕ Hinzufügen" zusammengelegt (`import.html` verlinkt zu `/songs/`,
  kein eigener Songs-Nav-Punkt mehr).
- **Songs:** Interpret wird jetzt auch in der Song-Detailansicht angezeigt (war schon da, geprüft).
  Titel/Interpret nachträglich editierbar (neu: `PUT /api/songs/{id}`, Stift-Icon in `viewSong`,
  `songs/static/app.js`). Wirkt im gemeinsamen Katalog (für alle mit dem Song).
- **Performance:** N+1-Query-Fix in `songs/api.py::list_playlists()`/`get_playlist()` – neue Batch-Funktionen
  `songs/srs.py::progress_many()` (pro Playlist) und `progress_by_song()` (pro Song), ersetzen die Schleife
  über `srs.progress()` pro Playlist/Song.
- **Wortschatztest:** 3 Level (15/20/Rest, `core/vocab_model.py::LEVEL_SIZES`/`level_bounds()`), Zwischenstand
  nach jedem Level wird sofort gespeichert (`test_level_done.html`, Routen `/test/continue`, `/test/finish`).
  "Genau"-Modus: bei "Kenne ich" auf ein echtes Wort kommt (wenn eine Wörterbuch-Übersetzung existiert) eine
  Multiple-Choice-Frage mit 4 deutschen Bedeutungen (`vm.mc_options()`, `test_confirm.html`, Route
  `/test/confirm`). Neue Spalte `test_answers.confirmed` (Migration `0006_test_confirmed.sql`). Explizite
  "⏸ Pause"-Option in `test_item.html` (Session bleibt erhalten, anders als "Ganz abbrechen"), Resume-Banner
  auf der Bibliothek-Startseite.
- **Deck-Rekalibrierung nach Kalibrierung:** Neue `core/vocab_model.py::reconcile_status_after_calibration()`
  (+ `core/db.py::unknown_without_progress()`/`reset_status()`) – pauschal (nie gelernt) auf "unknown"
  gesetzte Wörter fallen nach einem (neuen) Wortschatztest automatisch aus dem Deck, wenn das neue Modell
  sie als klar bekannt einstuft (p ≥ 0.9). Läuft nach jedem Level-Abschluss und beim finalen Abschluss.
- **Interpret bei Text-Import:** neues Feld `documents.artist` (Migration `0005_doc_artist.sql`), optionales
  Formularfeld in `import.html`, Anzeige in `library.html`/`document.html`.
- **Statistik-Seite (MVP):** neue Route `/statistik` (`web/extras.py`), Template `statistik.html`, verlinkt
  von `/einstellungen`. Zeigt Texte-Status (bekannt/im Lernen/geschätzter Wortschatz, Momentaufnahme – keine
  Zeitreihe, da Texte keine Review-Log-Tabelle haben) + aggregierten Songs-Fortschritt. Streak-Kachel ist
  Platzhalter ("coming soon").
- **Übersetzungsmodell-Presets:** `settings.html` hat jetzt 3 Klick-Buttons (gpt-oss-120b/-20b,
  llama-3.1-8b-instant), die das Modellfeld vorbefüllen, zum schnellen Durchprobieren.
- Neue Tests: `tests/test_texte/test_vocab_model.py` (Level-Grenzen, Reconciliation).

**Noch offen / nicht umgesetzt:**
- **Phase 6, Bug "grüne Wörter im Deck":** Luca bestätigte, es passiert auf `/doc/{id}/deck`. Im Code
  (`web/extras.py::deck_rows()`, `core/db.py::doc_lemma_summary`/`doc_marked_function_lemmas`) sieht die
  Status-Filterung korrekt aus – ein Wort mit `status='known'` kann über diese Query eigentlich nicht
  auftauchen. **Noch nicht live reproduziert** (siehe nächster Schritt). Verdacht: Homograph-Fall (gleiche
  Oberflächenform, zwei `lemma_id`s) oder Stale-Reload zwischen zwei Browser-Tabs.

# Exakter nächster Schritt
**Runde 2 (Plan freigegeben 2026-12-07): Phase 0 ist umgesetzt, Phase 1–9 stehen aus.**
Plan (für die Umsetzung durch Sonnet geschrieben, Phasen der Reihe nach abarbeiten):
`~/.claude/plans/tingly-bubbling-popcorn-of-dfbc4dd8-34a4-4ad6-a8be-b34444a993ae.md`

**Phase 0 erledigt (2026-12-07):** Postgres 16 per Homebrew läuft, DBs `wortradar`, `wr_dev`, `wr_test`, `wr_test2`
angelegt. Schutzsperre in `tests/conftest.py` (lokal + Name `wr_test*`), Tests lesen die `.env` nicht mehr
(`WR_NO_DOTENV=1`). Baseline: 75 grün, 10 rot – die 10 waren Umgebungsfehler (die `.env` schaltete den Login ein,
API-Aufrufe lieferten 401), kein Codefehler. Jetzt 97 grün. `core/profiling.py` (`WR_PROFILE=1`), App-Icon mit
Modus lokal/online (`tools/make_app.sh`, Icon ist neu gebaut = lokal), `tools/sync_db.py` + `tests/test_sync_db.py`.

**NÄCHSTER SCHRITT für Luca (0.6):** laufende App beenden (`kill $(lsof -ti :8000)`), dann
`.venv/bin/python -m tools.sync_db holen --trocken` (nur zählen), danach `... holen`, dann Icon doppelklicken.
Nicht von Sonnet auszuführen (liest die Supabase-Adresse aus der `.env`). Noch nie gegen Supabase gelaufen;
Hinweis: lokal ist der Eigentümer Superuser (RLS egal), bei Supabase greift zusätzlich `set_identity()`.

**Phase 1 erledigt (2026-12-07):** `core/pg.py` Registry statt `threading.local` (Verbindungen überleben Thread-Ende, Wiederholung von Lese-Abfragen nach Abbruch, ein Roundtrip für search_path+Rolle), `core/db.py` autocommit + `get_tx()`; `delete_document` prüft jetzt die Besitzer-ID (vorher konnte jeder Nutzer fremde Zeilen/Tokens per ID löschen). 112 Tests grün.

**Phase 2 erledigt (2026-12-07):** `vocab_model` (Pool-Cache, Modell-Cache 60 s pro Nutzer mit `save_model`/`forget_model_cache`, `estimate_vocab_size` per lru_cache), `db.meta_get_many`, `dict_size` 10 min gecacht (`dict_size_invalidate` in `dict_store`), `db.lemma_stats_for_docs`/`kind_counts_for_docs`, `coverage._compute_stats`/`doc_stats_many`, Bibliothek + Unlocks nutzen die Bündelung. `tests/conftest.truncate()` leert die Caches. 128 Tests grün. Gemessen lokal: `/einstellungen` 9 → 2 Abfragen, Bibliothek unabhängig von der Dokumentzahl (3 bei Dokumenten).

**Phase 3 erledigt (2026-12-07):** `songs/api.get_song` (6 Abfragen, egal wie lang der Song; vorher 2 pro Zeile + 1 pro Zeile Abdeckung), `pipeline.coverage`/`coverage_check`, `build_words` (Wörter-IDs im Stapel, `executemany`), `translate_song` (Vorkommen einmal geladen, schreibt nichts bei inzwischen ersetztem Text und meldet den Song dann nicht als fertig), `add_expressions`, `srs.progress` (2 statt 3 Abfragen, optionale `ids`), `srs.next_card(ids=)`, `translate.llm_available` 30 s gecacht, Frontend pollt nur bei sichtbarem Tab alle 5 s, Migration `0007_songs_perf.sql`, `pg.Conn.executemany(page_size=500)`. Golden-Tests (`tests/test_songs/golden_build.py`) belegen identische Ergebnisse. 140 Tests grün. Gemessen lokal bei 60 Zeilen: build_words 16 Abfragen, translate_song 13, get_song 6, /status 0.
Folgepunkt (nicht im Plan): die Lernkarte `/songs/api/study/…/next` braucht 17 Abfragen pro Karte (online ≈ 0,4 s).

**Phase 4 erledigt (2026-12-07):** Bug „grüne Wörter werden abgefragt“. `core/coverage.py`: `GREEN_P = 0.5` + `is_green(status, p)` als EINE Regel (`web/main.word_known` und `extras.deck_rows` nutzen sie); Quiz fragt nur rote Wörter (`QUIZ_P_MAX` entfällt), `_compute_stats`-Defizite (= „Wörter bis 98 %“), `unlock_words` und `global_roi_words` überspringen grüne Wörter; Coverage-Prozent unverändert. `web/static/app.js`: Klick schickt `{known: gewünschter Zustand}` und färbt ALLE Vorkommen (`setKnown`), Passage-Markierung ebenso; `toggle_word` setzt den Zustand explizit. `tests/test_texte/test_gruen.py`. 183 Tests grün.

**Phase 5 erledigt (2026-12-07):** Bibliothek zeigt „📄 Texte“ und „🎵 Songs“ (`songs/library.py::library_songs`, 3 Abfragen unabhängig von der Songzahl; Karten mit Cover/Interpret/% verstanden → `/songs/#/s/{id}`), Leerzustand mit zwei Knöpfen, Song-Lernen verlinkt in `learn.html`/`learn_done.html`, Tab „Bibliothek“ in der Songs-Oberfläche aktiv markiert. `tests/test_songs/test_library.py`. 194 Tests grün.

**Phase 6 erledigt (2026-12-07):** `db.update_document_meta` (nur eigene Dokumente, leerer Titel = keine Änderung), `POST /doc/{id}/meta`, `<details>`-Formular in `document.html`. `tests/test_texte/test_doc_meta.py`.

**Phase 7 erledigt (2026-12-07):** Tab-Leiste auch im Wortschatztest (`test_item`/`test_confirm`, Tab „Test“ aktiv), Pause-Banner auch in der Bedeutungsfrage (`test_paused` ohne `pending`-Bedingung), aktive Tabs für Dokument/Deck/Quiz/Unlocks (Bibliothek), Statistik (Profil), Lexikon. `tests/test_texte/test_navigation.py`. 211 Tests grün.

**Phase 8 erledigt (2026-12-07):** Migration `0008_app_config.sql` (`songs.app_config`), `songs/translate.py`: `model_for(kind)` (Admin-Wahl, 60 s Cache, Standard `MODEL_FOR`), `active_models`, `set_model`, `groq_models`, `benchmark`, `STATUS_HOOK` (Groq-Minutenlimit sichtbar in der Statusleiste), `web/admin_routes.py` + `admin.html` (`/admin`, `ADMIN_EMAILS`), Admin-Link in den Einstellungen, Abschnitt dort umbenannt in „Übersetzung im Texte-Deck“; Worker loggt mit `WR_PROFILE=1` die Dauer je Stufe. `tests/test_songs/test_admin.py`. 229 Tests grün. Klick-Smoketest auf `wr_dev`: Bibliothek 5 Abfragen, Profil 3, `/admin` 2.

**Phase 9 erledigt (2026-12-07):** AGENTS.md (Grün-Regel, Verbindungs-Registry, Abfragezahl als Maßstab, Caches, Admin), `docs/ENTWICKLUNG.md` (Admin, Profiling), STATUS.md.

**Nachtrag (2026-12-07): Anbieter frei wählbar.** `core/ollama.py` (installierte Ollama-Modelle, Adresse säubern), `songs/translate.py`: `provider()` (Admin-Wahl vor Umgebung), `set_config/get_config`, `endpoint()`, `default_model`, Modellwahl je Anbieter, `provider_models`, `_groq` auch für eigene OpenAI-kompatible Server (Tageslimit nur bei Groq), `_ollama` mit Modell/Adresse; `/admin`: Anbieter, URLs, Schlüssel (nie angezeigt), Modellliste per JS, Datenbank-Anzeige (lokal/extern); Einstellungen: Ollama-Modelle zum Antippen; spaCy wird beim Start vorgewärmt. 257 Tests grün. Server-Zeiten lokal gemessen: 3–40 ms je Seite (wr_dev, Beispieldaten) – an der App liegt es nicht; Luca nutzt die lokale DB `wortradar` noch nicht (leer, `holen` steht aus).

**Supabase hat mehrere Nutzer (2026-12-07):** `l.lauria@icloud.com` = `2d6ec209-cc0c-4ec3-88fd-df1dbf929e88` (Luca), dazu `lena.lauria@web.de`, `joshbymail@gmail.com` und `local` (104 Zeilen ohne Login). `tools/sync_db`: `nutzer` (nur lesen), `holen --nutzer <id>` holt NUR dessen Zeilen plus die gemeinsamen Tabellen (Lena/Josh/local bleiben unberührt, werden nicht kopiert). **Offen für Phase 10:** `zurueck` bricht bei mehreren Nutzern in Supabase absichtlich ab (würde deren Daten löschen). Vor dem Online-Gehen muss `zurueck` nur Lucas Zeilen ersetzen (Nutzer-Tabellen per DELETE WHERE user_id, Katalog-Tabellen per Upsert) – noch nicht gebaut.

**Runde 2 ist im Code fertig.** Nächster Schritt liegt bei Luca:
1. (falls noch nicht geschehen) Phase 0.6: alte App auf Port 8000 beenden, `.venv/bin/python -m tools.sync_db holen --trocken`, dann `holen`, Icon doppelklicken (lokal, mit deinen Daten). Auf Port 8000 und 5256 laufen noch alte Instanzen gegen Supabase.
2. Lokal durchklicken: Bibliothek (Texte + Songs), Wort mehrfach anklicken, Quiz/Deck/Unlocks, Titel bearbeiten, Wortschatztest mit Tab-Leiste und Pause-Banner, `/admin` (Modell testen).
3. Wenn alles passt: Phase 10 laut Plan („Online gehen“: `pruefen`, `zurueck`, `bash tools/make_app.sh --online`, mit `WR_PROFILE=1` messen). Sonnet setzt das nicht um.

Offen/Ideen: Lernkarte der Songs braucht 17 Abfragen pro Karte (online ≈ 0,4 s); Deck-Bug „grüne Wörter im Deck“ ist durch die Grün-Regel und das Umfärben aller Vorkommen sehr wahrscheinlich behoben, aber nicht am echten Datensatz bestätigt.

Kernbefunde der Analyse (Details im Plan):
- Langsamkeit: `core/db.py` braucht 3 Roundtrips pro Abfrage (kein autocommit); Bibliothek ruft `doc_stats`
  pro Dokument auf und lädt bei jedem Aufruf das ganze `test_pool`-JSON; `core/pg.py` verliert seine
  Thread-Verbindungen, weil AnyIO Worker-Threads nach 10 s Leerlauf beendet → neue TLS-Verbindung nach Irland;
  Songs-API und Song-Worker machen Einzelabfragen pro Zeile/Wort.
- Bug „grüne Wörter abgefragt“: Quiz/Unlocks/Top-10 nehmen auch grün angezeigte Wörter (Prior p ≥ 0.5);
  außerdem färbt ein Klick nur ein Vorkommen eines Wortes um.
- Die Modell-Presets in den Einstellungen gelten nur fürs Texte-Deck, nicht für die Song-Übersetzung.
- Texte-Tabellen haben RLS ohne Policies für `wortradar_app` → `core/db.py` NICHT auf `core.pg` umstellen.

**Entscheidung Luca (2026-12-07): komplett lokal bis zum Online-Gehen.** Supabase wird bis dahin weder benutzt
noch verändert. Daten einmal Supabase → lokal kopieren (`tools/sync_db.py holen`), beim Online-Gehen lokal →
Supabase zurück (`zurueck`, mit Sicherung). Lokale DBs: `wortradar` (Lucas Daten, App-Icon), `wr_dev`
(Klicktests), `wr_test`/`wr_test2` (pytest). Achtung: die App spielt beim Start Migrationen in die verbundene DB ein.

Nie `.env` lesen, nie gegen Supabase testen oder die App gegen Supabase starten, DB `wortradar` nie anfassen.

Weiterhin offen aus 2026-12-06: Altdaten-Import, Screenshots, `v2` → `master`.

# Danach (priorisiert)
1. Deck-Bug fixen (Punkt 8b, siehe oben)
2. Texte-Bereich mehrsprachig (lang-Spalte in lemmas, Sprachmodule aus songs/textproc)
3. Gemeinsame Lernansicht für Text- und Song-Karten
4. Streak-Funktion (Statistik-Seite hat schon die Kachel vorbereitet)

# Offene Fragen / bekannte Bugs
- **Recht (vor jeder Öffnung für andere Nutzer!):** docs/research/recht-und-datenschutz.md. Privat ok. Ab Beta:
  gemeinsamer Katalog mit Lyrics + Zeilenübersetzungen = öffentliche Zugänglichmachung (🔴). Lösung: Lyrics und
  line_translations pro Nutzer (RLS), geteilt nur Wörter/Wörterbuch + MusicBrainz-Metadaten; Spotify-Embed-,
  YouTube- und ytmusicapi-Abrufe nur im Privatbetrieb. Impressum + Datenschutzerklärung nötig.
- Online-Hosting: Worker-Thread läuft im Web-Prozess; bei mehreren Instanzen nur eine mit Worker starten.
- `dictionary` (Wörterbuch) ist für alle Nutzer gemeinsam; manuelle Korrekturen gelten für alle. Gleiches
  gilt jetzt auch explizit für `songs.title`/`artist` (neu editierbar, siehe oben) – wirkt im Katalog für alle.
- Groq-Tagesbudget ist global, nicht pro Nutzer.
- Deck-Bug Punkt 8b (siehe oben) – ungeklärt, braucht Live-Repro.

# Letzte Änderung
2026-12-17 – core/ollama.py, songs/translate.py, web/admin_routes.py, web/extras.py, web/templates/{admin,settings}.html, tests/test_ollama.py, tests/test_songs/test_anbieter.py, AGENTS.md – Durchklicktest gegen `wr_dev` (alle Seiten, Wortschatztest, Umfärben, Deck, Unlocks: keine Fehler, Abfragezahlen konstant bei 12 Dokumenten). Zwei Befunde behoben: Ollama-Modelle werden jetzt nach `capabilities` aus `/api/show` gefiltert (Einbettungsmodelle wie bge-m3 tauchen nicht mehr in der Modellauswahl auf), und eine fehlende Modellinstallation nennt die installierten Alternativen statt nur „ollama pull …“. AGENTS.md nannte falsche CSS-Klassen (`wr-known` statt `known`).

2026-12-07 (7) – Phase 4 der Runde 2: core/coverage.py, web/main.py, web/extras.py, web/static/app.js, web/templates/quiz.html, tests/test_texte/test_gruen.py – Grün-Regel überall, Klick färbt alle Vorkommen.

2026-12-07 (6) – Phase 3 der Runde 2: songs/api.py, songs/pipeline.py, songs/srs.py, songs/translate.py, songs/static/app.js, core/pg.py, supabase/migrations/0007_songs_perf.sql, tests/test_songs/test_buendeln.py + golden_build.py – Songs-API und Worker bündeln.

2026-12-07 (5) – Phase 2 der Runde 2: core/db.py, core/vocab_model.py, core/coverage.py, core/dictionary.py, web/main.py, web/extras.py, tests/conftest.py, tests/test_texte/test_abfragen_buendeln.py – Abfragen bündeln, Caches.

2026-12-07 (4) – Phase 1 der Runde 2: core/pg.py (Verbindungs-Registry), core/db.py (autocommit, get_tx, delete_document mit Besitzerprüfung), tests/test_pg_verbindungen.py, tests/test_texte/test_db_schicht.py.

2026-12-07 (3) – Phase 0 der Runde 2: tests/conftest.py (Schutzsperre, kein .env), songs/config.py (WR_NO_DOTENV),
core/profiling.py (+ Zähler in core/pg.py, core/db.py, Middleware in web/main.py), core/pg.migrate(dsn_override),
tools/make_app.sh (Modus lokal/online), tools/sync_db.py, tests/test_profiling.py, tests/test_sync_db.py,
docs/ENTWICKLUNG.md, .gitignore – lokale Testumgebung, Messwerkzeug, Daten-Kopierwerkzeug.

2026-12-07 (2) – nur STATUS.md – Runde 2 analysiert und geplant (Performance, Grün-Bug, offene Punkte 3/4/6/11),
Plan freigegeben, Umsetzung folgt durch Sonnet. `tools/make_app.sh` erzeugt `WortRadar.app` (Doppelklick-Start).

2026-12-07 (1) – 12 UX-Feedback-Punkte (Nav/Struktur, Songs-Edits, Performance-N+1, Wortschatztest-3-Level +
Genau-Modus + Pause, Deck-Reconciliation nach Kalibrierung, Statistik-Seite, Übersetzungs-Presets) – Luca
hat die zusammengeführte v2-App ausprobiert und Feedback gesammelt; Details siehe Plan-Datei oben.
