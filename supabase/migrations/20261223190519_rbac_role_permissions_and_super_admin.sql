-- =========================================================================== --
-- Legacy migration 20261223190519: rbac_role_permissions_and_super_admin
-- (2026-12-23, dashboard era — recreated verbatim from the statements recorded
-- in supabase_migrations.schema_migrations so local history matches remote 1:1)
--
-- Fresh-install note: the original session created the `userrole` enum and the
-- `users`/`admins` tables in the SQL editor BEFORE this migration was recorded,
-- so they appear in no migration file. On the live project this file is
-- version-matched and never re-runs; the guarded block below only fills that
-- gap on a fresh project so the migrations that follow (users ALTERs, RLS
-- policies) find the objects they expect.
-- =========================================================================== --

-- --------------------------------------------------------------------------
-- Fresh-install prerequisites (idempotent, no-ops where objects exist)
-- --------------------------------------------------------------------------
DO $$ BEGIN
    CREATE TYPE userrole AS ENUM ('SUPER_ADMIN', 'ADMIN', 'DEVELOPER', 'SUPPORT', 'USER');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS public.users (
    id                   VARCHAR(32) PRIMARY KEY,
    email                VARCHAR(255) NOT NULL,
    full_name            VARCHAR(255) NOT NULL,
    hashed_password      VARCHAR(255) NOT NULL,
    role                 userrole     NOT NULL DEFAULT 'USER',
    is_active            BOOLEAN      NOT NULL DEFAULT true,
    phone                VARCHAR(32),
    bio                  TEXT,
    email_verified       BOOLEAN      NOT NULL DEFAULT true,
    display_name         VARCHAR(120),
    organization         VARCHAR(160),
    country              VARCHAR(80),
    profession           VARCHAR(120),
    avatar               TEXT,
    headline             VARCHAR(200),
    skills               TEXT,
    expertise            TEXT,
    experience_level     VARCHAR(40),
    portfolio_url        VARCHAR(300),
    linkedin_url         VARCHAR(300),
    onboarding_completed BOOLEAN      NOT NULL DEFAULT false,
    session_epoch        INTEGER      NOT NULL DEFAULT 0,
    created_at           TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_email ON public.users (email);

CREATE TABLE IF NOT EXISTS public.admins (
    id            UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name          TEXT        NOT NULL,
    email         TEXT        NOT NULL,
    password_hash TEXT        NOT NULL,
    role          TEXT        NOT NULL DEFAULT 'admin',
    is_active     BOOLEAN     NOT NULL DEFAULT true,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
DO $$ BEGIN
    ALTER TABLE public.admins ADD CONSTRAINT admins_email_unique UNIQUE (email);
EXCEPTION WHEN duplicate_table THEN NULL; END $$;

-- --------------------------------------------------------------------------
-- Original statements (verbatim)
-- --------------------------------------------------------------------------
-- RBAC structure mirroring the application's RolePermission / PlatformSetting
-- models (aegis/db.py). Idempotent: safe to re-run.

CREATE TABLE IF NOT EXISTS public.role_permissions (
    id          VARCHAR(32) PRIMARY KEY,
    role        VARCHAR(16) NOT NULL,
    permission  VARCHAR(64) NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_role_permissions_role ON public.role_permissions (role);
CREATE INDEX IF NOT EXISTS ix_role_permissions_permission ON public.role_permissions (permission);
CREATE UNIQUE INDEX IF NOT EXISTS ux_role_permissions_role_perm ON public.role_permissions (role, permission);

CREATE TABLE IF NOT EXISTS public.platform_settings (
    key        VARCHAR(64) PRIMARY KEY,
    value      TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Seed the permission matrix. SUPER_ADMIN holds every platform permission.
INSERT INTO public.role_permissions (id, role, permission)
SELECT substr(md5(r.role || ':' || p.perm), 1, 32), r.role, p.perm
FROM (VALUES
    ('super_admin'),
    ('admin'),
    ('developer'),
    ('support'),
    ('user')
) AS r(role)
CROSS JOIN (VALUES
    ('users.read'), ('users.create'), ('users.update'), ('users.delete'), ('users.suspend'),
    ('projects.read'), ('projects.manage'), ('projects.delete'),
    ('scans.read'), ('scans.manage'),
    ('reports.read'), ('tickets.manage'),
    ('api.customers.manage'), ('api.keys.manage'), ('api.usage.read'),
    ('platform.settings.manage'), ('audit_logs.read')
) AS p(perm)
WHERE
    r.role = 'super_admin'
    OR (r.role = 'admin' AND p.perm IN (
        'users.read','users.update','users.delete','users.suspend',
        'projects.read','projects.manage','projects.delete',
        'scans.read','scans.manage','reports.read','tickets.manage',
        'api.keys.manage','api.usage.read','platform.settings.manage','audit_logs.read'))
    OR (r.role = 'developer' AND p.perm IN (
        'projects.read','projects.manage','scans.read','scans.manage','reports.read'))
    OR (r.role = 'support' AND p.perm IN (
        'tickets.manage','users.read','audit_logs.read'))
ON CONFLICT (role, permission) DO NOTHING;

INSERT INTO public.platform_settings (key, value) VALUES
    ('registration_allowed', 'true'),
    ('ai_enabled', 'false'),
    ('maintenance_mode', 'false')
ON CONFLICT (key) DO NOTHING;
