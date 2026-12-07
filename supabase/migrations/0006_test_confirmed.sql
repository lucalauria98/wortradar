-- "Genau"-Modus: bei "kenne ich" wird bei echten Wörtern (nicht Pseudowörtern)
-- zusätzlich die deutsche Bedeutung per Multiple-Choice bestätigt.
-- NULL = nicht gefragt (Pseudowort oder keine Wörterbuch-Übersetzung vorhanden),
-- 1 = richtige Bedeutung gewählt, 0 = falsche gewählt (Ja-Antwort war wohl geraten).
ALTER TABLE test_answers ADD COLUMN IF NOT EXISTS confirmed INTEGER;
