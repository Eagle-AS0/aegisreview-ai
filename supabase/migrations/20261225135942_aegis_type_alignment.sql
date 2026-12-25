-- =========================================================================== --
-- AegisReview — migration 20261225135942: FK column type alignment
--
-- Repair migration found by scripts/schema_manifest.py parity checking: 37
-- foreign-key columns were created as unbounded VARCHAR, while the SQLAlchemy
-- models give every FK the referenced column's exact type (VARCHAR(32), via
-- SQLALchemy 2.0 type propagation). Widening down to VARCHAR(32) is safe: the
-- columns hold 32-char hex ids or NULL. No data is touched.
-- =========================================================================== --

ALTER TABLE public.ai_connection_tests   ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.ai_recommendations    ALTER COLUMN scan_id             TYPE VARCHAR(32);
ALTER TABLE public.ai_recommendations    ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.api_keys              ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.api_request_log       ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.developer_requests    ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.developer_requests    ALTER COLUMN reviewed_by_id      TYPE VARCHAR(32);
ALTER TABLE public.finding_verifications ALTER COLUMN reviewer_id         TYPE VARCHAR(32);
ALTER TABLE public.findings              ALTER COLUMN verified_by_id      TYPE VARCHAR(32);
ALTER TABLE public.oauth_codes           ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.password_reset_tokens ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.project_files         ALTER COLUMN project_id          TYPE VARCHAR(32);
ALTER TABLE public.project_files         ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.project_health_scores ALTER COLUMN project_id          TYPE VARCHAR(32);
ALTER TABLE public.project_health_scores ALTER COLUMN scan_id             TYPE VARCHAR(32);
ALTER TABLE public.project_messages      ALTER COLUMN project_id          TYPE VARCHAR(32);
ALTER TABLE public.project_messages      ALTER COLUMN sender_id           TYPE VARCHAR(32);
ALTER TABLE public.projects              ALTER COLUMN assigned_to_id      TYPE VARCHAR(32);
ALTER TABLE public.projects              ALTER COLUMN owner_id            TYPE VARCHAR(32);
ALTER TABLE public.review_messages       ALTER COLUMN author_id           TYPE VARCHAR(32);
ALTER TABLE public.review_requests       ALTER COLUMN assigned_developer_id TYPE VARCHAR(32);
ALTER TABLE public.review_requests       ALTER COLUMN project_id          TYPE VARCHAR(32);
ALTER TABLE public.review_requests       ALTER COLUMN requester_id        TYPE VARCHAR(32);
ALTER TABLE public.scan_jobs             ALTER COLUMN owner_id            TYPE VARCHAR(32);
ALTER TABLE public.scan_jobs             ALTER COLUMN project_id          TYPE VARCHAR(32);
ALTER TABLE public.scan_jobs             ALTER COLUMN scan_id             TYPE VARCHAR(32);
ALTER TABLE public.scans                 ALTER COLUMN owner_id            TYPE VARCHAR(32);
ALTER TABLE public.scans                 ALTER COLUMN project_id          TYPE VARCHAR(32);
ALTER TABLE public.support_tickets       ALTER COLUMN assigned_to_id      TYPE VARCHAR(32);
ALTER TABLE public.support_tickets       ALTER COLUMN creator_id          TYPE VARCHAR(32);
ALTER TABLE public.support_tickets       ALTER COLUMN developer_id        TYPE VARCHAR(32);
ALTER TABLE public.system_logs           ALTER COLUMN actor_id            TYPE VARCHAR(32);
ALTER TABLE public.system_notifications  ALTER COLUMN scan_id             TYPE VARCHAR(32);
ALTER TABLE public.system_notifications  ALTER COLUMN user_id             TYPE VARCHAR(32);
ALTER TABLE public.ticket_messages       ALTER COLUMN author_id           TYPE VARCHAR(32);
ALTER TABLE public.user_ai_provider_configs ALTER COLUMN user_id          TYPE VARCHAR(32);
ALTER TABLE public.user_identities       ALTER COLUMN user_id             TYPE VARCHAR(32);
