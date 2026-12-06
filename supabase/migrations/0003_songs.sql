-- Songs (ehemals SONGS2ANKI) im eigenen Schema.
-- Gemeinsamer Katalog: songs, lines, words, occurrences, Übersetzungen, cards.
-- Pro Nutzer (RLS): playlists, playlist_songs, card_states, reviews, settings.
CREATE SCHEMA IF NOT EXISTS songs;
SET search_path TO songs, public;

CREATE TABLE playlists (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL DEFAULT public.app_uid(),
    source_url  TEXT NOT NULL,
    title       TEXT,
    target_lang TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'new',
    error       TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX playlists_user ON playlists(user_id);

CREATE TABLE songs (
    id              TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    artist          TEXT,
    isrc            TEXT,
    match_key       TEXT,
    cover           TEXT,
    video_id        TEXT,
    credits         TEXT,
    original_artist TEXT,
    source_lang     TEXT,
    lyrics          TEXT,
    lyrics_source   TEXT,
    status          TEXT NOT NULL DEFAULT 'pending',
    error           TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX songs_match ON songs(match_key);
CREATE INDEX songs_isrc ON songs(isrc);

CREATE TABLE song_isrcs (
    isrc    TEXT PRIMARY KEY,
    song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE
);

CREATE TABLE playlist_songs (
    playlist_id TEXT NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    song_id     TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    user_id     TEXT NOT NULL DEFAULT '',
    position    INTEGER NOT NULL,
    added_at    TEXT NOT NULL,
    PRIMARY KEY (playlist_id, song_id)
);
CREATE INDEX playlist_songs_order ON playlist_songs(playlist_id, position);
CREATE INDEX playlist_songs_song ON playlist_songs(song_id);

-- Eintrag gehört immer dem Besitzer der Sammlung (auch wenn der Worker ihn anlegt)
CREATE FUNCTION playlist_songs_owner() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  SELECT user_id INTO NEW.user_id FROM songs.playlists WHERE id = NEW.playlist_id;
  RETURN NEW;
END $$;
CREATE TRIGGER playlist_songs_owner BEFORE INSERT ON playlist_songs
  FOR EACH ROW EXECUTE FUNCTION playlist_songs_owner();

CREATE TABLE song_translations (
    song_id     TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    target_lang TEXT NOT NULL,
    status      TEXT NOT NULL,
    error       TEXT,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (song_id, target_lang)
);
CREATE INDEX song_translations_status ON song_translations(status);

CREATE TABLE lines (
    id      TEXT PRIMARY KEY,
    song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    idx     INTEGER NOT NULL,
    text    TEXT NOT NULL,
    lang    TEXT NOT NULL
);
CREATE INDEX lines_song ON lines(song_id, idx);

CREATE TABLE words (
    id         TEXT PRIMARY KEY,
    lang       TEXT NOT NULL,
    form       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (lang, form)
);

CREATE TABLE occurrences (
    id         TEXT PRIMARY KEY,
    word_id    TEXT NOT NULL REFERENCES words(id),
    song_id    TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
    line_id    TEXT NOT NULL REFERENCES lines(id) ON DELETE CASCADE,
    token_idx  INTEGER NOT NULL,
    char_start INTEGER NOT NULL,
    char_end   INTEGER NOT NULL,
    surface    TEXT NOT NULL,
    lemma      TEXT,
    pos        TEXT,
    morph      TEXT,
    role       TEXT,
    head_idx   INTEGER
);
CREATE INDEX occ_word ON occurrences(word_id);
CREATE INDEX occ_song ON occurrences(song_id);
CREATE INDEX occ_line ON occurrences(line_id);

CREATE TABLE line_translations (
    line_id     TEXT NOT NULL REFERENCES lines(id) ON DELETE CASCADE,
    target_lang TEXT NOT NULL,
    text        TEXT NOT NULL,
    source      TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (line_id, target_lang)
);

CREATE TABLE occurrence_translations (
    occurrence_id TEXT NOT NULL REFERENCES occurrences(id) ON DELETE CASCADE,
    target_lang   TEXT NOT NULL,
    meaning       TEXT NOT NULL,
    lemma         TEXT,
    note          TEXT,
    phrase        TEXT,
    source        TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    PRIMARY KEY (occurrence_id, target_lang)
);

CREATE TABLE cards (
    id          TEXT PRIMARY KEY,
    word_id     TEXT NOT NULL REFERENCES words(id),
    target_lang TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    UNIQUE (word_id, target_lang)
);

CREATE TABLE card_states (
    user_id    TEXT NOT NULL DEFAULT public.app_uid(),
    card_id    TEXT NOT NULL REFERENCES cards(id),
    fsrs       TEXT NOT NULL,
    state      INTEGER NOT NULL,
    due        TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, card_id)
);
CREATE INDEX card_states_due ON card_states(user_id, due);

CREATE TABLE reviews (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL DEFAULT public.app_uid(),
    card_id     TEXT NOT NULL REFERENCES cards(id),
    song_id     TEXT,
    rating      INTEGER NOT NULL,
    reviewed_at TEXT NOT NULL,
    duration_ms INTEGER
);
CREATE INDEX reviews_card ON reviews(user_id, card_id, reviewed_at);

CREATE TABLE translation_cache (
    key        TEXT PRIMARY KEY,
    response   TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE llm_usage (
    day      TEXT NOT NULL,
    provider TEXT NOT NULL,
    model    TEXT NOT NULL,
    requests INTEGER NOT NULL DEFAULT 0,
    tokens   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, provider, model)
);

CREATE TABLE settings (
    user_id TEXT NOT NULL DEFAULT coalesce(public.app_uid(), ''),
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);

-- ── Rechte und Row Level Security ───────────────────────────────────────────
GRANT USAGE ON SCHEMA songs TO wortradar_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA songs TO wortradar_app;

DO $$
DECLARE t text;
BEGIN
  -- pro Nutzer: nur eigene Zeilen (der Worker sieht alles)
  FOREACH t IN ARRAY ARRAY['playlists','playlist_songs','card_states','reviews','settings'] LOOP
    EXECUTE format('ALTER TABLE songs.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE songs.%I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY own ON songs.%I TO wortradar_app
      USING (user_id = public.app_uid() OR public.app_is_worker())
      WITH CHECK (user_id = public.app_uid() OR public.app_is_worker())$p$, t);
  END LOOP;
  -- gemeinsamer Katalog: App-Rolle darf alles, Supabase-REST (anon/authenticated) nichts
  FOREACH t IN ARRAY ARRAY['songs','song_isrcs','song_translations','lines','words','occurrences',
                           'line_translations','occurrence_translations','cards','translation_cache','llm_usage'] LOOP
    EXECUTE format('ALTER TABLE songs.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY app ON songs.%I TO wortradar_app USING (true) WITH CHECK (true)', t);
  END LOOP;
END $$;
