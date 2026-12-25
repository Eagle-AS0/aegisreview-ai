-- =========================================================================== --
-- AegisReview — migration 20261225135309: Row Level Security on every table
--
-- Posture (three enforced layers — see docs/database/RLS_SECURITY.md):
--
--   Layer 1 — the FastAPI backend authorizes every request server-side from
--   the caller's DB role (aegis/security.py); the browser never talks to
--   PostgreSQL directly and never asserts roles or permissions.
--
--   Layer 2 — THIS MIGRATION: RLS is ENABLED on every public table, and NO
--   policy is granted to the REST roles (anon / authenticated). PostgreSQL
--   RLS is deny-by-default, so any access attempt through the Supabase
--   REST/GraphQL surface with an anon or authenticated key returns zero rows
--   — the strictest possible interpretation of the access matrix ("users see
--   only their own projects", "developers only assigned projects", … nothing
--   is exposed through that surface at all).
--
--   Layer 3 — Supabase Storage policies (migration 20261225135334) keep every
--   bucket private with owner-scoped access.
--
-- We deliberately do NOT use FORCE ROW LEVEL SECURITY: the application server
-- connects as the table owner and must keep full access (it *is* the
-- authorization layer). Enabling RLS without policies therefore never affects
-- the application — it only walls off the anon/authenticated REST roles.
--
-- NOTE on the two pre-existing users policies and the admin-tier policies:
-- they are kept intentionally. They are dormant while the app uses its own
-- JWT auth (auth.users is empty), but they document the intended posture and
-- become active automatically if Supabase Auth is ever adopted.
-- =========================================================================== --

ALTER TABLE public.users                    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_identities          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.developer_requests       ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.password_reset_tokens    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.oauth_codes              ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scans                    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.findings                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.review_requests          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.finding_verifications    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.review_messages          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_messages         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.role_permissions         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.platform_settings        ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.support_tickets          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket_messages          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.system_notifications     ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.system_logs              ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_files            ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reports                  ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.supported_languages      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scan_jobs                ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.api_keys                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.api_request_log          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.project_health_scores    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_recommendations       ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_ai_provider_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_connection_tests      ENABLE ROW LEVEL SECURITY;

-- The legacy hand-built table is not part of the application schema, but it
-- holds credential material — it gets the same wall.
ALTER TABLE public.admins ENABLE ROW LEVEL SECURITY;

-- Belt-and-braces: no table-creating shortcuts for REST roles on the schema.
REVOKE CREATE ON SCHEMA public FROM anon, authenticated;
