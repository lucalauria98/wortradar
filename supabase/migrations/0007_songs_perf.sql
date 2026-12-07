-- Der Hintergrund-Worker sucht alle 10 s nach Vorkommen ohne Grammatik (morph/role). Ohne Index liest das
-- bei jedem Durchlauf die ganze Tabelle; der Teilindex enthält nur die (meist null) offenen Zeilen.
CREATE INDEX IF NOT EXISTS occ_needs_morph ON songs.occurrences(line_id) WHERE morph IS NULL OR role IS NULL;
