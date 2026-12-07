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
1. **Gegen eine echte Test-Postgres laufen lassen** (`DATABASE_URL=postgresql://…/wr_test pytest -q`) –
   in dieser Session war kein `.env`/DATABASE_URL verfügbar, der komplette obige Codestand ist bisher nur
   per Python-Syntaxcheck und Jinja2-Template-Parsing geprüft, NICHT end-to-end gelaufen.
2. `python -m web` starten und manuell durchklicken: Nav in allen Bereichen (inkl. Songs-SPA) sichtbar,
   Hinzufügen-Seite, Songtitel bearbeiten, Wortschatztest Level 1→3 inkl. Genau-Modus und Pause/Resume,
   Statistik-Seite, Settings-Presets.
3. **Deck-Bug (Punkt 8b) live reproduzieren:** Dokument importieren, ein Wort grün klicken, `/doc/{id}/deck`
   öffnen – prüfen ob/wie es dort auftaucht, dann gezielt fixen (siehe Verdacht oben).
4. Rest der ursprünglichen Setup-Schritte (siehe git-Historie 2026-12-06) weiterhin offen: `.env` mit echten
   Supabase-Daten, Altdaten-Import, Screenshots, `v2` → `master`.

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
2026-12-07 – 12 UX-Feedback-Punkte (Nav/Struktur, Songs-Edits, Performance-N+1, Wortschatztest-3-Level +
Genau-Modus + Pause, Deck-Reconciliation nach Kalibrierung, Statistik-Seite, Übersetzungs-Presets) – Luca
hat die zusammengeführte v2-App ausprobiert und Feedback gesammelt; Details siehe Plan-Datei oben.
