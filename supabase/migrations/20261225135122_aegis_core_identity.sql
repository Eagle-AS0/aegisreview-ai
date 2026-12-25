-- =========================================================================== --
-- AegisReview — migration 20261225135122: core identity & auth tables
--
-- Mirrors the SQLAlchemy models in aegis/db.py exactly (User, UserIdentity,
-- DeveloperRequest, PasswordResetToken, OAuthCode) so that a database built
-- from these files is column-for-column identical to what the application's
-- `create_all` would produce on a fresh PostgreSQL. Where the live database
-- already had a partial hand-built `users` table (2026-12-23), this migration
-- repairs it additively — no existing rows are touched.
-- =========================================================================== --

-- --------------------------------------------------------------------------- --
-- Enumerated types. SQLAlchemy Enum(UserRole) stores member *names*.
-- --------------------------------------------------------------------------- --
DO $$
BEGIN
    CREATE TYPE userrole AS ENUM ('SUPER_ADMIN', 'ADMIN', 'DEVELOPER', 'SUPPORT', 'USER');
EXCEPTION
    WHEN duplicate_object THEN NULL;  -- already exists (live DB)
END $$;

-- Defensive: older databases may predate some labels.
ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'SUPER_ADMIN';
ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'ADMIN';
ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'DEVELOPER';
ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'SUPPORT';
ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'USER';

-- --------------------------------------------------------------------------- --
-- updated_at maintenance helper (used by later migrations as well)
-- --------------------------------------------------------------------------- --
CREATE OR REPLACE FUNCTION public.aegis_touch_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

-- --------------------------------------------------------------------------- --
-- users — add the §16/§17 profile + session columns the hand-built table lacked
-- --------------------------------------------------------------------------- --
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS display_name        VARCHAR(120);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS organization        VARCHAR(160);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS country             VARCHAR(80);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS profession          VARCHAR(120);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS avatar              TEXT;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS headline            VARCHAR(200);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS skills              TEXT;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS expertise           TEXT;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS experience_level    VARCHAR(40);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS portfolio_url       VARCHAR(300);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS linkedin_url        VARCHAR(300);
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS onboarding_completed BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE public.users ADD COLUMN IF NOT EXISTS session_epoch       INTEGER NOT NULL DEFAULT 0;

-- The model declares created_at non-nullable with a server default.
ALTER TABLE public.users ALTER COLUMN created_at SET NOT NULL;

-- Performance index used by the admin user-list path (mirrors _ensure_indexes).
CREATE INDEX IF NOT EXISTS ix_users_role ON public.users (role);

-- --------------------------------------------------------------------------- --
-- user_identities — OAuth account linking; (provider, provider_sub) unique
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.user_identities (
    id           VARCHAR(32) PRIMARY KEY,
    user_id      VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    provider     VARCHAR(32)  NOT NULL,
    provider_sub VARCHAR(255) NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_provider_sub UNIQUE (provider, provider_sub)
);
CREATE INDEX IF NOT EXISTS ix_user_identities_user_id ON public.user_identities (user_id);

-- --------------------------------------------------------------------------- --
-- developer_requests — §17 controlled developer onboarding (application only;
-- the role is granted exclusively by a Super Admin approval)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.developer_requests (
    id             VARCHAR(32) PRIMARY KEY,
    user_id        VARCHAR(32)  NOT NULL UNIQUE REFERENCES public.users (id) ON DELETE CASCADE,
    status         VARCHAR(20)  NOT NULL DEFAULT 'pending',
    note           TEXT,
    reviewed_by_id VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    reviewed_at    TIMESTAMPTZ,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_developer_requests_user_id ON public.developer_requests (user_id);

DROP TRIGGER IF EXISTS trg_developer_requests_touch ON public.developer_requests;
CREATE TRIGGER trg_developer_requests_touch
    BEFORE UPDATE ON public.developer_requests
    FOR EACH ROW EXECUTE FUNCTION public.aegis_touch_updated_at();

-- --------------------------------------------------------------------------- --
-- password_reset_tokens — server-side single-use reset enforcement
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.password_reset_tokens (
    id         VARCHAR(32) PRIMARY KEY,
    user_id    VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    token_hash VARCHAR(64)  NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ  NOT NULL,
    used       BOOLEAN      NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_password_reset_tokens_user_id   ON public.password_reset_tokens (user_id);
CREATE INDEX IF NOT EXISTS ix_password_reset_tokens_token_hash ON public.password_reset_tokens (token_hash);

-- --------------------------------------------------------------------------- --
-- oauth_codes — single-use short-lived exchange codes (tokens stay off URLs)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.oauth_codes (
    id         VARCHAR(32) PRIMARY KEY,
    code       VARCHAR(64)  NOT NULL UNIQUE,
    user_id    VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ  NOT NULL,
    used       BOOLEAN      NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_oauth_codes_code    ON public.oauth_codes (code);
CREATE INDEX IF NOT EXISTS ix_oauth_codes_user_id ON public.oauth_codes (user_id);
