-- Legal consent records (Terms of Service + Privacy Policy acceptance).
--
-- The application server creates the equivalent table automatically on
-- cold start via SQLAlchemy create_all (additive, safe on existing
-- databases — no drops, no recreation). This migration provides the same
-- structure for Supabase-managed schemas with proper RLS for the
-- PostgREST/anon+authenticated roles used by the dashboard project.
--
-- IMPORTANT: the application connects with its own database role and
-- performs all consent writes server-side after authentication; the RLS
-- policies below only need to guarantee that the REST surface can never
-- read or write another user's consent rows.

CREATE TABLE IF NOT EXISTS public.consent_records (
    id               VARCHAR(32) PRIMARY KEY,
    user_id          VARCHAR(32) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    terms_version    VARCHAR(16) NOT NULL,
    privacy_version  VARCHAR(16) NOT NULL,
    consent_method   VARCHAR(24) NOT NULL DEFAULT 'signup',
    accepted_at      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_consent_records_user_id ON public.consent_records (user_id);
CREATE INDEX IF NOT EXISTS ix_consent_records_accepted_at ON public.consent_records (accepted_at);

ALTER TABLE public.consent_records ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public' AND tablename = 'consent_records'
  ) THEN
    -- a user may see only their own consent history
    CREATE POLICY consent_select_own ON public.consent_records
      FOR SELECT USING (user_id = current_setting('request.jwt.claims', true)::json->>'sub');

    -- consent is written by the application server (service role bypasses
    -- RLS); the REST surface is denied inserts/updates/deletes explicitly
    CREATE POLICY consent_no_rest_insert ON public.consent_records
      FOR INSERT WITH CHECK (false);
    CREATE POLICY consent_no_rest_update ON public.consent_records
      FOR UPDATE USING (false);
    CREATE POLICY consent_no_rest_delete ON public.consent_records
      FOR DELETE USING (false);
  END IF;
END $$;
