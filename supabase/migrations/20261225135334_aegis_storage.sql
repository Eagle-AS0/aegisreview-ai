-- =========================================================================== --
-- AegisReview — migration 20261225135334: private storage buckets + policies
--
-- Four PRIVATE buckets, created up-front so the application (or an operator)
-- can adopt object storage without a schema change. Current application
-- behaviour is deliberate and unchanged: uploaded project payloads are
-- analysed transiently and discarded (privacy by design — nothing at rest),
-- and §17 avatars are size-capped inline data-URLs. See
-- docs/database/STORAGE_ARCHITECTURE.md for the adoption/retention runbook.
--
-- All buckets are private (public=false): every read goes through
-- owner-scoped policies or short-lived signed URLs minted server-side.
-- The service key never ships to the browser.
-- =========================================================================== --

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES
  ('project-uploads', 'project-uploads', false, 26214400,
   ARRAY['application/zip', 'application/x-zip-compressed', 'application/x-tar',
         'application/gzip', 'application/octet-stream']),
  ('security-reports', 'security-reports', false, 10485760,
   ARRAY['application/pdf', 'text/html', 'application/json', 'text/plain',
         'text/csv', 'application/xml']),
  ('chat-attachments', 'chat-attachments', false, 10485760,
   ARRAY['image/png', 'image/jpeg', 'image/webp', 'image/gif',
         'application/pdf', 'text/plain']),
  ('profile-avatars', 'profile-avatars', false, 2097152,
   ARRAY['image/png', 'image/jpeg', 'image/webp', 'image/gif'])
ON CONFLICT (id) DO NOTHING;

-- Owner-scoped policies: an authenticated user may read and write objects only
-- inside their own top-level folder (auth.uid()::text). No anon policy exists
-- → anonymous access is denied everywhere. Staff/tooling reads happen with the
-- server-side (service) key only, which bypasses RLS and never leaves the
-- backend. Path convention: {user_id}/{object_name}.
DO $$
DECLARE
    b text;
BEGIN
    FOREACH b IN ARRAY ARRAY['project-uploads', 'security-reports',
                             'chat-attachments', 'profile-avatars']
    LOOP
        EXECUTE format('DROP POLICY IF EXISTS %I ON storage.objects', 'aegis_' || b || '_owner');
        EXECUTE format($p$
            CREATE POLICY %I ON storage.objects
            FOR ALL TO authenticated
            USING (bucket_id = '%1$s'
                   AND (storage.foldername(name))[1] = auth.uid()::text)
            WITH CHECK (bucket_id = '%1$s'
                        AND (storage.foldername(name))[1] = auth.uid()::text)
        $p$, 'aegis_' || b || '_owner');
    END LOOP;
END $$;
