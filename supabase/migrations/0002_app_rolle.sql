-- App-Rolle und Hilfsfunktionen für Row Level Security.
-- Die App verbindet sich als Eigentümer und wechselt per SET ROLE in diese Rolle.
-- Diese Rolle hat KEIN BYPASSRLS: alle Policies greifen.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wortradar_app') THEN
    CREATE ROLE wortradar_app NOLOGIN NOBYPASSRLS;
  END IF;
  BEGIN
    EXECUTE 'GRANT wortradar_app TO ' || quote_ident(current_user);
  EXCEPTION WHEN OTHERS THEN NULL;  -- Superuser braucht die Mitgliedschaft nicht
  END;
END $$;

-- Für wen arbeitet die Verbindung gerade? (gesetzt von core/pg.py)
CREATE OR REPLACE FUNCTION public.app_uid() RETURNS text
  LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('app.user_id', true), '') $$;

-- Hintergrund-Worker: arbeitet nutzerübergreifend (Import, Lyrics, Übersetzung)
CREATE OR REPLACE FUNCTION public.app_is_worker() RETURNS boolean
  LANGUAGE sql STABLE AS $$ SELECT coalesce(current_setting('app.worker', true), '') = '1' $$;

GRANT USAGE ON SCHEMA public TO wortradar_app;
GRANT EXECUTE ON FUNCTION public.app_uid(), public.app_is_worker() TO wortradar_app;
