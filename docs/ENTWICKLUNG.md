# Entwickeln & Testen

## Lokal arbeiten (Stand: komplett lokal bis zum Online-Gehen)

Postgres läuft lokal per Homebrew (`brew install postgresql@16`, `brew services start postgresql@16`).
Binaries: `export PATH=/opt/homebrew/opt/postgresql@16/bin:$PATH`. Der Superuser ist dein macOS-Nutzer, daher
Adressen **ohne** Nutzernamen: `postgresql://localhost:5432/<datenbank>`.

| Datenbank | Zweck | Wer benutzt sie |
|---|---|---|
| `wortradar` | deine echten Daten (Kopie aus Supabase, dann täglich benutzt) | App-Icon, `tools/sync_db.py` |
| `wr_dev` | Spielwiese für Klicktests | Entwicklung |
| `wr_test`, `wr_test2` | automatische Tests, werden geleert | `pytest` |

Anlegen (einmalig): `createdb wortradar wr_dev wr_test wr_test2` (je ein Aufruf pro Name).

**Achtung:** `core.pg.migrate()` läuft bei jedem App-Start gegen die verbundene Datenbank. Die App nie mit der
Supabase-`DATABASE_URL` aus `.env` starten, solange die lokale Phase läuft, sonst landen neue Migrationen vorzeitig
in Supabase.

### App-Icon

```bash
bash tools/make_app.sh            # lokal (Standard): Datenbank "wortradar", kein Login, Postgres wird bei Bedarf gestartet
bash tools/make_app.sh --online   # wie früher: Supabase aus .env
```

Der Modus steckt fest im Icon. Beim Doppelklick im anderen Modus beendet das Icon den laufenden Server und startet
ihn neu (PID/Modus stehen in `.wortradar.pid` / `.wortradar.mode`, Log in `wortradar.log`).

### Daten aus Supabase holen (einmalig, macht der Mensch, nicht ein Agent)

1. Laufende App beenden: `kill $(lsof -ti :8000)`
2. `.venv/bin/python -m tools.sync_db holen --trocken` (nur zählen, nichts schreiben), dann ohne `--trocken`
3. Icon doppelklicken: läuft lokal mit deinen Daten, ohne Login.

Weitere Befehle: `pruefen` (vergleicht lokal und Supabase), `zurueck` (beim Online-Gehen, legt vorher eine lokale
Sicherung `wr_backup_…` an), `wiederherstellen wr_backup_…`. Details im Kopf von `tools/sync_db.py`.
Jede neue Tabelle in einer Migration muss auch in `tools/sync_db.TABLES` stehen (ein Test prüft das).

## Starten (Entwicklung, ohne Icon)

```bash
source .venv/bin/activate
# Klicktests gegen die Spielwiese, ohne Login, ohne Groq, ohne Hintergrund-Worker, mit Abfragezähler:
SUPABASE_URL= SUPABASE_ANON_KEY= GROQ_API_KEY= WORTRADAR_WORKER=0 WR_PROFILE=1 \
  DATABASE_URL=postgresql://localhost:5432/wr_dev python -m web --local-only --port 8765
```

`.env` siehe `.env.example`. Supabase (später): **Session pooler** (Port 5432), nicht Transaction pooler –
die App setzt pro Verbindung `app.user_id` und die Rolle `wortradar_app`.

### Messen mit `WR_PROFILE=1`

Pro Anfrage eine Zeile im Server-Log: `[profil] GET / 200 · 31 ms · 3 Abfragen · 0 neue Verbindungen`.
Lokal sind Millisekunden kein Maßstab (keine Netzwerklatenz zur Datenbank in Irland). **Maßstab ist die Zahl der
Abfragen pro Seite**: wenige Abfragen = online schnell.

## Tests

Die Tests laufen gegen ein **echtes Postgres** (RLS, Rollen und `ON CONFLICT` verhalten sich in SQLite anders).
Eine leere Datenbank reicht, die Migrationen laufen automatisch:

```bash
DATABASE_URL=postgresql://localhost:5432/wr_test .venv/bin/pytest -q
```

Schutz in `tests/conftest.py`: Die Tests brechen ab, wenn die Datenbank nicht lokal ist **oder** ihr Name nicht mit
`wr_test` beginnt (sie leeren Tabellen!). Die Tests lesen nie die `.env` (`WR_NO_DOTENV=1`, Login und Groq sind
abgeschaltet).

## Admin-Seite (`/admin`)

**Anbieter** für die Song-Übersetzung: Groq (Schlüssel in der Seite oder `GROQ_API_KEY`), Ollama (Adresse frei wählbar,
die installierten Modelle werden live aus `/api/tags` gelesen) oder ein eigener OpenAI-kompatibler Server (Adresse,
Schlüssel, Modell). Schlüssel werden gespeichert, aber nie wieder angezeigt. Online sind Ollama und eigene Adressen
gesperrt, außer `WORTRADAR_ALLOW_CUSTOM_AI=1`. Die Modellwahl gilt je Anbieter getrennt. Die Texte-Deck-Übersetzung
(Einstellungen) zeigt ebenfalls die installierten Ollama-Modelle zum Antippen.

Modelle für die **Song-Übersetzung** (Wörter / Zeilen) umschalten und mit drei Beispielzeilen testen (Dauer, Tokens).
Die Wahl liegt in `songs.app_config` (gilt für alle, 60 s Cache, Standard = `translate.MODEL_FOR`). Zugang: lokal ohne
Login jeder; mit Supabase-Login nur E-Mails aus `ADMIN_EMAILS` (kommagetrennt, Umgebungsvariable). Mit `WR_PROFILE=1`
loggt der Worker die Dauer jeder Stufe (`[profil] Worker: …`); Wartezeiten wegen des Groq-Minutenlimits stehen in der
Statusleiste der Songs-Oberfläche.

## Datenbank

- Migrationen: `supabase/migrations/NNNN_name.sql`, werden beim Start der Reihe nach angewendet (`core/pg.migrate`).
- Nutzertrennung: `core/pg.py` meldet `app.user_id`; Policies in `0003_songs.sql` und `0004_lexikon.sql`.
  Der Texte-Bereich (`public.documents` …) filtert zusätzlich selbst per `user_id`.
- Der Song-Worker läuft als `app.worker = 1` und sieht alle Sammlungen.
