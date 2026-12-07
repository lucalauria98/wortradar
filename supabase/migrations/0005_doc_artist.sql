-- Interpret/Autor für Text-Dokumente (z. B. per Text-Import hinzugefügte Songs).
-- Optional, NULL = kein Interpret angegeben.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS artist TEXT;
