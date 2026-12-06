-- Mein Lexikon (ehemals personalLexikon): Wörter, die ich kenne – pro Sprache.
CREATE TABLE IF NOT EXISTS public.lexikon (
    user_id  TEXT NOT NULL DEFAULT public.app_uid(),
    lang     TEXT NOT NULL,            -- en | it | …
    word     TEXT NOT NULL,            -- Grundform (oder Wortform, wenn keine bekannt)
    source   TEXT NOT NULL DEFAULT 'text',   -- text | datei | hand
    added_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, lang, word)
);

GRANT SELECT, INSERT, UPDATE, DELETE ON public.lexikon TO wortradar_app;
ALTER TABLE public.lexikon ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.lexikon FORCE ROW LEVEL SECURITY;
CREATE POLICY own ON public.lexikon TO wortradar_app
  USING (user_id = public.app_uid()) WITH CHECK (user_id = public.app_uid());
