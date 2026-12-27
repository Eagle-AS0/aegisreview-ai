-- =========================================================================== --
-- AegisReview — migration 20261227080227: fix storage owner policy predicates
--
-- Migration 20261225135334 built each policy with:
--   format('CREATE POLICY %I ... USING (bucket_id = ''%1$s'' ...)',
--          'aegis_' || bucket || '_owner')
-- %1$s is format()'s FIRST argument, so the live predicate became
-- bucket_id = 'aegis_<bucket>_owner' (the POLICY name), which never matches
-- a real bucket: authenticated users could not access even their own folder
-- (fail-closed; the service-role bypass was unaffected, and at fix time
-- storage.objects held 0 rows, so there is no data impact).
--
-- This migration drops and recreates the four policies with the bucket name
-- passed as %L literals (one argument per placeholder — USING and WITH CHECK
-- each need their own). Idempotent: safe to re-apply. Applied to production
-- via Supabase migration history (version 20261227080227) and verified in
-- pg_policies: bucket_id = '<bucket>' for all four buckets.
-- =========================================================================== --

DO $$
DECLARE
    b text;
BEGIN
    FOREACH b IN ARRAY ARRAY['project-uploads', 'security-reports',
                             'chat-attachments', 'profile-avatars']
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS %I ON storage.objects', 'aegis_' || b || '_owner');
        EXECUTE format(
            'CREATE POLICY %I ON storage.objects FOR ALL TO authenticated '
            'USING (bucket_id = %L AND (storage.foldername(name))[1] = auth.uid()::text) '
            'WITH CHECK (bucket_id = %L AND (storage.foldername(name))[1] = auth.uid()::text)',
            'aegis_' || b || '_owner', b, b);
    END LOOP;
END $$;
