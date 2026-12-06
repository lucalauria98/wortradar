# 📡 WortRadar

**Verstehen, bevor du anfängst.** WortRadar zerlegt Texte und Songs in Wörter, gleicht sie mit *deinem* Wortschatz ab und sagt dir vorher: *„Diese Zeile verstehst du, diese nicht – und das sind die 12 Vokabeln, mit denen du den Song freischaltest.“* Die fehlenden Wörter lernst du mit Spaced Repetition (FSRS), übersetzt im Kontext der jeweiligen Zeile.

> **Problem:** Vokabel-Apps üben Listen, die mit dem, was ich lesen oder hören will, nichts zu tun haben.
> **Lösung:** Der eigene Stoff (Songs, Bücher, Untertitel) bestimmt, was gelernt wird – und die App rechnet aus, wie wenig dafür nötig ist.

`Python` · `FastAPI` · `PostgreSQL/Supabase mit Row Level Security` · `spaCy` · `FSRS` · `offene LLMs (gpt-oss, Qwen) über Groq oder Ollama` · `Vanilla JS` · `83 Tests`

<!-- Screenshots: docs/screenshots/*.png -->

## Was die App kann

| Bereich | Funktionen |
|---|---|
| **Texte** (Englisch) | Einfügen oder Datei (TXT, PDF, EPUB, SRT, VTT, LRC) · Abdeckung pro Text und Zeilen-Ampel · Wort antippen oder Passage markieren = „kenne ich nicht“ · Schnell-Quiz für unsichere Wörter · Deck-Liste mit editierbarer Übersetzung · **Unlocks**: mit wie wenigen Wörtern ein Text 98 % erreicht, beste Wörter über alle Texte |
| **Songs** (Italienisch, weitere vorbereitet) | Song per Suche oder Link (Spotify, Apple Music, YouTube, Deezer; auch ganze Playlists) · Originaltext wird gesucht (LRCLIB, MusicBrainz, YouTube Music) · jedes Wort wird Karteikarte · Übersetzung von Wort, Zeile und festen Ausdrücken im Kontext · Grammatik-Rollen kleiner Wörter · Katalog: jeder Song wird nur einmal analysiert |
| **Wortschatztest** | 3-Minuten-Ja/Nein-Test mit Pseudowörtern (Rate-Korrektur) → geschätzte Wortschatzgröße und Prognose für jedes Wort |
| **Lernen** | FSRS (Anki-Nachfolger) · eine Karte pro Wort über alle Quellen · Lückentext aus der eigenen Zeile · „Im Kontext übersetzen“ auf der Karte |
| **Mein Lexikon** | Wörter, die ich schon kenne, per Text oder Datei übernehmen (Grundformen, keine Duplikate) · pro Sprache · Export als `knownWords.txt` |
| **Übersetzung** | Offline-Wörterbuch (Ding, GPL) → offenes LLM im Kontext → MyMemory als Notlösung · nur offene Modelle: Groq (gpt-oss), lokal per Ollama oder eigener OpenAI-kompatibler Anbieter |

## Schnellstart

```bash
git clone https://github.com/lucalauria98/wortradar.git && cd wortradar
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm && python -m spacy download it_core_news_lg
cp .env.example .env          # DATABASE_URL (Supabase) eintragen, optional GROQ_API_KEY
uvicorn web.main:app --reload # http://localhost:8000
```

Ohne `SUPABASE_URL`/`SUPABASE_ANON_KEY` läuft die App ohne Login als ein Nutzer. Das Datenbankschema legt die App beim Start selbst an (`supabase/migrations`).

**Alte lokale Daten übernehmen** (SQLite aus wortradar bzw. SONGS2ANKI):
```bash
python -m tools.import_sqlite --user <supabase-user-id> --songs pfad/songs2anki.db --texte pfad/wortradar.db
```

## Aufbau

```
core/       Texte: Import, NLP (spaCy), Wortschatzmodell, Abdeckung, FSRS, Wörterbuch + KI
            pg.py: gemeinsame Postgres-Schicht, Nutzerkontext für Row Level Security
songs/      Songs: Quellen, Lyrics, Tokenizer, Kontext-Übersetzung, Worker, JSON-API, Oberfläche
lexikon/    Mein Lexikon
web/        FastAPI-App: Seiten (Jinja), bindet /songs ein, gemeinsamer Login
supabase/   SQL-Migrationen inkl. Rollen und RLS-Policies
tools/      Import alter SQLite-Daten
tests/      83 Tests gegen echtes Postgres
```

Mehr: [Architektur](docs/ARCHITEKTUR.md) · [Funktions-Checkliste der Zusammenführung](docs/FUNKTIONEN.md) · [Entwickeln & Testen](docs/ENTWICKLUNG.md)

## Entscheidungen

| Entscheidung | Warum | Preis dafür |
|---|---|---|
| **Drei Apps → eine** (wortradar, SONGS2ANKI, personalLexikon) | Gleicher Kern: Text → Wörter → mit Wortschatz vergleichen → lernen. Ein Login, eine Datenbank, keine doppelte Pflege | Zwei Datenmodelle (Texte, Songs) leben vorerst nebeneinander |
| **Nutzertrennung in der Datenbank** (RLS + Sitzungsvariable `app.user_id`) | Die Datenbank filtert selbst; ein vergessenes `WHERE user_id` kann keine fremden Daten zeigen. Übernommener SQL-Code blieb fast unverändert | Braucht Session-Pooler statt Transaction-Pooler; eigene App-Rolle ohne BYPASSRLS |
| **Gemeinsamer Katalog, privater Lernstand** | Ein Song wird einmal analysiert und übersetzt, nicht pro Nutzer: spart LLM-Tokens | Katalogtabellen brauchen klare Regeln, wer was sieht |
| **Songs-Bereich ist für private Nutzung gebaut** | Lyrics und Zeilenübersetzungen sind urheberrechtlich geschützt. Privat gedeckt (Privatkopie); jeder sieht nur Songs seiner Sammlungen | Vor einer Beta mit anderen Nutzern: Lyrics und Zeilenübersetzungen pro Nutzer statt im Katalog, Song-Quellen auf MusicBrainz umstellen ([Rechtsrecherche](docs/research/recht-und-datenschutz.md)) |
| **Nur offene Modelle** (gpt-oss, Qwen; Groq oder Ollama) | Unabhängig von einem Anbieter, lokal betreibbar, Lizenz Apache 2.0 | Etwas schwächer als die besten geschlossenen Modelle |
| **Wörterbuch vor KI** | Häufige Wörter kosten keine Anfrage; KI nur für Kontext und Lücken | Wörterbuch-Treffer passen manchmal nicht zum Kontext → Knopf „Im Kontext übersetzen“ |
| **Tokenizer entscheidet, spaCy annotiert nur** | Ein Modellfehler darf nie ein Wort verschlucken; jedes Wort jeder Zeile wird Karte | Eigene Regeln für Apostrophe, Klitika |
| **Eigene Adressen für KI nur lokal** | Online könnte sonst ein Nutzer den Server an interne Adressen schicken (SSRF) | Online ist Ollama nur per Server-Konfiguration möglich |
| **Tests gegen echtes Postgres** | RLS, Konflikt-Klauseln und Rollen verhalten sich in SQLite anders | Lokaler Postgres nötig zum Testen |

## Status

- ✅ Texte, Songs, Wortschatztest, Lernen, Lexikon, Einstellungen in einer App
- ✅ Supabase mit RLS, Import alter Daten (mit echten Daten geprüft: 20 Songs, 1.965 Karten, Lernstand vollständig)
- ⏳ Vor Öffnung für andere Nutzer: Lyrics/Zeilenübersetzungen pro Nutzer, Quellen über MusicBrainz, Impressum und Datenschutzerklärung ([Recherche](docs/research/recht-und-datenschutz.md))
- ⏳ Texte-Bereich mehrsprachig machen (heute Englisch; Songs und Lexikon können schon Italienisch)
- ⏳ Eine gemeinsame Lernansicht für Text- und Song-Karten
- ⏳ Wortschatztest „Genau“-Modus (Bedeutung statt Ja/Nein)

## Lizenz

MIT · Offline-Wörterbuch: [Ding](https://www-user.tu-chemnitz.de/~fri/ding/) (GPL), wird zur Laufzeit geladen, nicht mitgeliefert.
