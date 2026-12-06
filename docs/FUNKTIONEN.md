# Funktions-Checkliste der Zusammenführung (06.12.2026)

Jede Funktion der drei alten Apps und wo sie jetzt steckt. ✅ = übernommen und geprüft (Test oder Durchlauf).

## wortradar (Streamlit `app.py` + Web-Frontend)

| Funktion | Jetzt | |
|---|---|---|
| Text einfügen / Datei (TXT, MD, PDF, EPUB, SRT, VTT, LRC) | `/import` | ✅ |
| Bibliothek mit Abdeckung je Text | `/` | ✅ |
| Text-Ansicht, Zeilen-Ampel, Zeitstempel | `/doc/{id}` | ✅ |
| Wort antippen = Farbe umdrehen | `/doc/{id}`, `web/static/app.js` | ✅ |
| Passage markieren → „kenne ich nicht“ (Komponente `clickable_text`) | `/doc/{id}`, `app.js`, `POST /words/unknown` | ✅ |
| Schnell-Quiz für unsichere Wörter | `/doc/{id}/quiz` | ✅ |
| Deck-Liste: Übersetzung und Status bearbeiten | `/doc/{id}/deck` | ✅ |
| „Fehlende ergänzen“ (Wörterbuch → KI → MyMemory) | `/doc/{id}/deck` | ✅ |
| „Alle im Kontext (KI)“ | `/doc/{id}/deck` | ✅ |
| „Alle ins Deck“ | `/doc/{id}/deck` | ✅ |
| Flip-Lernen pro Dokument und gemischt | `/learn?doc_id=…`, `/learn` | ✅ |
| Karte: „Im Kontext übersetzen“, Übersetzung korrigieren | `/learn` | ✅ |
| Meldung „Wort sitzt – bekannt“ bei Graduierung | `/learn` | ✅ |
| Wortschatztest mit Pseudowörtern | `/test` | ✅ |
| Unlocks je Dokument + „alle ins Lernen“ | `/unlocks` | ✅ |
| Beste Investition über alle Dokumente + „Top 10 ins Lernen“ | `/unlocks` | ✅ |
| KI-Anbieter einstellen und testen | `/einstellungen` | ✅ geändert: nur offene Modelle (Groq gpt-oss, Ollama, eigener Anbieter); Gemini/Claude entfernt |
| Offline-Wörterbuch herunterladen / Datei importieren | `/einstellungen` | ✅ |
| Aktive NLP-Engine anzeigen | `/einstellungen` | ✅ |
| Kalibrierung löschen | `/einstellungen` | ✅ |
| Alle Daten löschen | `/einstellungen` | ✅ korrigiert: löscht nur die **eigenen** Daten (vorher online die aller Nutzer) |
| Login / Registrierung (Supabase) | `/login` | ✅ jetzt auch für Songs und Lexikon |
| SQLite lokal | – | ❌ bewusst entfernt (nur Supabase); Daten per `tools/import_sqlite.py` |

## SONGS2ANKI

| Funktion | Jetzt | |
|---|---|---|
| Suche (Deezer) und Links: Spotify, Apple Music, YouTube/YT Music, Deezer; Einzelsong, Playlist, Album | `/songs/` | ✅ 74 Tests |
| Katalog: jeder Song einmal (ISRC oder Interpret+Titel), Duplikate zusammenführen | `songs/pipeline.py` | ✅ |
| Lyrics-Suche: LRCLIB, Credits, MusicBrainz, YT-Music; sonst einfügen und bestätigen | `songs/lyrics.py` | ✅ neu: nur für Songs der eigenen Sammlungen sichtbar |
| Text bearbeiten, erneut versuchen | `/songs/` | ✅ |
| Tokenizer mit Klitika, Grundformen, Morphologie, Rollen kleiner Wörter | `songs/textproc.py` | ✅ |
| Übersetzung: Zeilen, Wörter im Kontext, feste Ausdrücke; Korrektur durch Nutzer | `songs/translate.py`, `/songs/` | ✅ |
| Groq-Tagesbudget (90 % der Gratisgrenze) | `songs/translate.py` | ✅ |
| Lernen: eine Karte pro Schreibweise, neue pro Tag, nie zweimal dieselbe Zeile | `songs/srs.py` | ✅ |
| Append-only Review-Log | `songs.reviews` | ✅ jetzt pro Nutzer |
| iPhone-Adresse im WLAN beim Start | `python -m web` | ✅ |
| Hintergrund-Worker | startet mit der App (`WORTRADAR_WORKER=0` schaltet ab) | ✅ |
| Ollama-Standardmodell `gemma3:12b` | `qwen3:8b` | geändert: Apache 2.0 statt Gemma-Lizenz; per `OLLAMA_MODEL` wählbar |
| Alte Datenbank umbauen (Katalog-Migration) | `tools/import_sqlite.py` | ✅ ersetzt; mit echten Daten geprüft |

## personalLexikon

| Funktion | Jetzt | |
|---|---|---|
| Neue Wörter aus Text in bekannte Wörter übernehmen, ohne Duplikate | `/lexikon` | ✅ jetzt mit Grundformen, pro Sprache |
| `knownWords.txt` | `/lexikon/export/{lang}.txt` | ✅ |
| Umlaut-Fehler von `split(/\W+/)` | – | behoben (spaCy-Tokenizer) |
| Firebase-Vorlage | – | entfällt (Supabase) |
