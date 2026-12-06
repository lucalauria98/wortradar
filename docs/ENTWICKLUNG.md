# Entwickeln & Testen

## Starten

```bash
source .venv/bin/activate
python -m web               # http://localhost:8000 (+ Adresse fürs iPhone im WLAN)
# oder: uvicorn web.main:app --reload
```

`.env` siehe `.env.example`. Supabase: **Session pooler** (Port 5432), nicht Transaction pooler –
die App setzt pro Verbindung `app.user_id` und die Rolle `wortradar_app`.

## Tests

Die Tests laufen gegen ein **echtes Postgres** (RLS, Rollen und `ON CONFLICT` verhalten sich in SQLite anders).
Eine leere Datenbank reicht, die Migrationen laufen automatisch:

```bash
createdb wr_test
DATABASE_URL=postgresql://postgres@localhost:5432/wr_test pytest -q
```

Nicht gegen die Produktionsdatenbank laufen lassen: die Tests leeren Tabellen.

## Datenbank

- Migrationen: `supabase/migrations/NNNN_name.sql`, werden beim Start der Reihe nach angewendet (`core/pg.migrate`).
- Nutzertrennung: `core/pg.py` meldet `app.user_id`; Policies in `0003_songs.sql` und `0004_lexikon.sql`.
  Der Texte-Bereich (`public.documents` …) filtert zusätzlich selbst per `user_id`.
- Der Song-Worker läuft als `app.worker = 1` und sieht alle Sammlungen.
