-- =========================================================================== --
-- Legacy migration 20261223190545: rls_policies_users_rbac
-- (2026-12-23, dashboard era — recreated verbatim from the statements recorded
-- in supabase_migrations.schema_migrations so local history matches remote 1:1)
-- =========================================================================== --

-- Row Level Security for the auth/RBAC tables.
--
-- Posture: RLS is ENABLED (never disabled globally) and access is deny-by-
-- default. The AegisReview backend connects as the database owner and enforces
-- role-based authorization itself in aegis/security.py; the owner is not
-- restricted by RLS, so the application keeps working unchanged. These
-- policies govern the Supabase REST roles (anon / authenticated) only, which
-- must never be able to read password hashes or the permission matrix.

-- 1. Helper: is the current Supabase-authenticated user an admin-tier account?
--    SECURITY DEFINER so a policy on public.users can consult public.users
--    without triggering infinite RLS recursion.
CREATE OR REPLACE FUNCTION public.aegis_is_admin()
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.users u
        WHERE lower(u.email) = lower(COALESCE(auth.jwt() ->> 'email', ''))
          AND u.role IN ('ADMIN'::userrole, 'SUPER_ADMIN'::userrole)
          AND u.is_active
    );
$$;

REVOKE ALL ON FUNCTION public.aegis_is_admin() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.aegis_is_admin() TO authenticated;

-- 2. Enable RLS (deny-by-default) on the auth and RBAC tables.
ALTER TABLE public.users            ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.platform_settings ENABLE ROW LEVEL SECURITY;

-- 3. users: a normal user may read only their OWN row; admin-tier accounts
--    may read every row. Nobody may read password hashes anonymously.
DROP POLICY IF EXISTS users_select_own   ON public.users;
DROP POLICY IF EXISTS users_select_admin ON public.users;

CREATE POLICY users_select_own ON public.users
    FOR SELECT TO authenticated
    USING (lower(email) = lower(COALESCE(auth.jwt() ->> 'email', '')));

CREATE POLICY users_select_admin ON public.users
    FOR SELECT TO authenticated
    USING (public.aegis_is_admin());

-- 4. role_permissions: readable by admin-tier only (it is the authz matrix).
DROP POLICY IF EXISTS role_permissions_select_admin ON public.role_permissions;
CREATE POLICY role_permissions_select_admin ON public.role_permissions
    FOR SELECT TO authenticated
    USING (public.aegis_is_admin());

-- 5. platform_settings: readable by admin-tier only.
DROP POLICY IF EXISTS platform_settings_select_admin ON public.platform_settings;
CREATE POLICY platform_settings_select_admin ON public.platform_settings
    FOR SELECT TO authenticated
    USING (public.aegis_is_admin());

-- 6. Remove the unused, dangerous table privileges the REST roles were granted
--    by default. anon/authenticated have no business truncating auth tables.
REVOKE TRUNCATE, TRIGGER, REFERENCES ON public.users            FROM anon, authenticated;
REVOKE TRUNCATE, TRIGGER, REFERENCES ON public.admins           FROM anon, authenticated;
REVOKE ALL ON public.role_permissions  FROM anon;
REVOKE ALL ON public.platform_settings FROM anon;
