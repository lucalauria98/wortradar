# Stand (2026-12-06)
- Funktioniert: Zusammenführung wortradar + SONGS2ANKI + personalLexikon auf Branch `v2`. Eine FastAPI-App
  (`python -m web`), nur Supabase/Postgres mit RLS, alle Funktionen übernommen (`docs/FUNKTIONEN.md`),
  KI nur offene Modelle. 83 Tests grün gegen echtes Postgres 16. Import alter SQLite-Daten mit echten Daten geprüft.
- In Arbeit: nichts

# Woran gerade gearbeitet wird
Zusammenführung abgeschlossen, noch nicht gegen die echte Supabase gestartet.

# Exakter nächster Schritt
1. `.env` anlegen (`.env.example`): DATABASE_URL = Supabase **Session pooler**, SUPABASE_URL/ANON_KEY, GROQ_API_KEY
   (aus `../SONGS2ANKI/.env` übernehmen).
2. `python -m web` starten → legt Schema + Rolle an. Login, Text importieren, Song hinzufügen.
3. Alte Daten: `python -m tools.import_sqlite --user <deine-supabase-id> --songs ../SONGS2ANKI/data/songs2anki.db --texte data/wortradar.db`
4. Screenshots nach `docs/screenshots/` und in die README.
5. Wenn alles läuft: `v2` → `master` mergen und pushen; SONGS2ANKI und personalLexikon archivieren.

# Danach (priorisiert)
1. Texte-Bereich mehrsprachig (lang-Spalte in lemmas, Sprachmodule aus songs/textproc)
2. Gemeinsame Lernansicht für Text- und Song-Karten
3. Wortschatztest „Genau"-Modus (Multiple Choice mit Bedeutung)

# Offene Fragen / bekannte Bugs
- **Recht (vor jeder Öffnung für andere Nutzer!):** docs/research/recht-und-datenschutz.md. Privat ok. Ab Beta:
  gemeinsamer Katalog mit Lyrics + Zeilenübersetzungen = öffentliche Zugänglichmachung (🔴). Lösung: Lyrics und
  line_translations pro Nutzer (RLS), geteilt nur Wörter/Wörterbuch + MusicBrainz-Metadaten; Spotify-Embed-,
  YouTube- und ytmusicapi-Abrufe nur im Privatbetrieb. Impressum + Datenschutzerklärung nötig.
- Online-Hosting: Worker-Thread läuft im Web-Prozess; bei mehreren Instanzen nur eine mit Worker starten.
- `dictionary` (Wörterbuch) ist für alle Nutzer gemeinsam; manuelle Korrekturen gelten für alle.
- Groq-Tagesbudget ist global, nicht pro Nutzer.

# Letzte Änderung
2026-12-06 – Zusammenführung (Branch v2): core/pg.py, supabase/migrations, songs/, lexikon/, web/extras.py, tools/import_sqlite.py, Doku
