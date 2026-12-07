-- Gemeinsame App-Einstellungen (z. B. welches Groq-Modell Songs übersetzt). Gilt für alle, geändert über /admin.
CREATE TABLE IF NOT EXISTS songs.app_config (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT
);
GRANT SELECT, INSERT, UPDATE, DELETE ON songs.app_config TO wortradar_app;
ALTER TABLE songs.app_config ENABLE ROW LEVEL SECURITY;
CREATE POLICY app ON songs.app_config TO wortradar_app USING (true) WITH CHECK (true);
