-- =========================================================================== --
-- AegisReview — migration 20261227080558: RLS on ALL public tables (dynamic)
--
-- Trigger: Supabase Security Advisor lint 0013 (rls_disabled_in_public)
-- flagged public.projects ("Table public.projects is public, but RLS has
-- not been enabled"). The lint fires when a table in a PostgREST-exposed
-- schema has relrowsecurity=false AND anon/authenticated hold SELECT.
-- A live check of production on 2026-12-27 showed all 29 public tables
-- already had relrowsecurity=true (migration 20261225135309) and the REST
-- roles held no SELECT/INSERT/UPDATE/DELETE grants — lint 0013 cannot
-- fire on that state (stale advisor cache or a different database).
--
-- This migration makes the posture provable for EVERY public table,
-- present and future, without a hardcoded list:
--   1. ENABLE ROW LEVEL SECURITY on every public ordinary/partitioned
--      table (idempotent no-op where already enabled);
--   2. REVOKE ALL table privileges from anon/authenticated (removes the
--      residual REFERENCES/TRIGGER/TRUNCATE grants held on 25 tables);
--   3. ALTER DEFAULT PRIVILEGES so tables created by postgres in public
--      no longer inherit REST-role grants in the first place.
-- Verified live after applying: 0 public tables without RLS, 0 grants to
-- anon/authenticated on public tables.
--
-- Deliberately ENABLE only — no FORCE ROW LEVEL SECURITY, no new policies:
-- the FastAPI backend connects as postgres (rolbypassrls=true on Supabase)
-- and is the authorization layer; anon/authenticated remain deny-by-default
-- (RLS on + no policy + no grant). service_role (BYPASSRLS) is unchanged.
-- Applying this migration is already reflected in production migration
-- history (version 20261227080558); this file keeps the repo in sync.
-- =========================================================================== --

DO $$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT c.relname AS table_name
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind IN ('r', 'p')
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', r.table_name);
    END LOOP;
END $$;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated;
