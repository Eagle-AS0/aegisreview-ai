-- ============================================================================
-- PRODUCTION BOOTSTRAP — project koidvejsmviqocbkclgr (us-east-1) ONLY
-- Owner decision 2026-12-27: this project is the canonical production DB.
--
-- WHAT: all 16 repo migrations concatenated in filename order
-- (no secrets inside). Applying them to an EMPTY Supabase project recreates
-- the full schema (tables, types, indexes, RLS + policies, storage
-- buckets/policies, role/permission seeds, legal consent records) exactly
-- as on the staging project ikmopfgsmifnsycpbtfe (verified 32 tables,
-- schema parity 16/16).
--
-- BEFORE RUNNING:
--   1. Supabase dashboard (koidvejsmviqocbkclgr) -> Table Editor.
--      If public.users already exists WITH rows, STOP — do not run this
--      blindly; the schema may already be (partially) applied.
--   2. If the project is empty (or users table missing), paste this whole
--      file into SQL Editor and Run. Report any error text if it fails.
--
-- AFTER RUNNING:
--   - Verify: SELECT count(*) FROM information_schema.tables
--             WHERE table_schema='public';  -- expect 32
--   - Set Vercel env (dashboard, never chat):
--       DATABASE_URL   = Session-pooler string from THIS project dashboard
--                        (Settings -> Database -> Connection string,
--                         :6543, sslmode=require) with the ROTATED password
--       SECRET_KEY     = fresh random value
--       RESEND_API_KEY + RESEND_FROM   (or SMTP_*)
--       GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET
--       PUBLIC_ORIGIN  = https://aegisreview-ai.vercel.app
--       SUPER_ADMIN_EMAIL + SUPER_ADMIN_PASSWORD  (only if this project
--                        has no SUPER_ADMIN row in public.users; the app
--                        creates/promotes on first boot, then remove them)
--   - Merge PR #81 and redeploy; confirm /api/health shows
--     "database_fallback":false.
-- ============================================================================


-- ===== [1/16] 20261223190519_rbac_role_permissions_and_super_admin.sql =====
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

-- ===== [2/16] 20261223190545_rls_policies_users_rbac.sql =====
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

-- ===== [3/16] 20261225135122_aegis_core_identity.sql =====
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

-- ===== [4/16] 20261225135145_aegis_projects_and_scans.sql =====
-- =========================================================================== --
-- AegisReview — migration 20261225135145: projects, scans, findings, artifacts
--
-- Mirrors aegis/db.py: Project, Scan, Finding, ProjectFile, Report,
-- ProjectHealthScore, ScanJob. Scan jobs carry the queue state (the DB — never
-- Redis — is the source of truth); uploaded payloads themselves are analysed
-- transiently and never stored in the database or object storage.
-- =========================================================================== --

DO $$
BEGIN
    CREATE TYPE scanstatus AS ENUM ('QUEUED', 'RUNNING', 'COMPLETE', 'FAILED');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- --------------------------------------------------------------------------- --
-- projects
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.projects (
    id             VARCHAR(32) PRIMARY KEY,
    name           VARCHAR(255) NOT NULL,
    slug           VARCHAR(255) NOT NULL,
    description    TEXT,
    language       VARCHAR(50),
    owner_id       VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    -- Developer workspace assignment (admin-managed; never self-granted)
    assigned_to_id VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT uq_project_owner_slug UNIQUE (owner_id, slug)
);
CREATE INDEX IF NOT EXISTS ix_projects_owner_id       ON public.projects (owner_id);
CREATE INDEX IF NOT EXISTS ix_projects_assigned_to_id ON public.projects (assigned_to_id);

-- --------------------------------------------------------------------------- --
-- scans — one analysis run over a snippet, file, archive or repository
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.scans (
    id            VARCHAR(32) PRIMARY KEY,
    project_id    VARCHAR(32)  REFERENCES public.projects (id) ON DELETE CASCADE,
    owner_id      VARCHAR(32)      NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    target        VARCHAR(512) NOT NULL,
    source_kind   VARCHAR(32)  NOT NULL,
    status        scanstatus   NOT NULL,
    score         INTEGER      NOT NULL,
    grade         VARCHAR(4)   NOT NULL,
    verdict       VARCHAR(64)  NOT NULL,
    risk_points   INTEGER      NOT NULL,
    n_critical    INTEGER      NOT NULL,
    n_high        INTEGER      NOT NULL,
    n_medium      INTEGER      NOT NULL,
    n_low         INTEGER      NOT NULL,
    n_info        INTEGER      NOT NULL,
    files_scanned INTEGER      NOT NULL,
    lines_scanned INTEGER      NOT NULL,
    duration_ms   INTEGER      NOT NULL,
    engine_version VARCHAR(16) NOT NULL,
    error         TEXT,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_scans_project_id ON public.scans (project_id);
CREATE INDEX IF NOT EXISTS ix_scans_owner_id   ON public.scans (owner_id);
CREATE INDEX IF NOT EXISTS ix_scans_status     ON public.scans (status);
CREATE INDEX IF NOT EXISTS ix_scans_created_at ON public.scans (created_at);

-- --------------------------------------------------------------------------- --
-- findings — one detected issue; triage state survives rescans via fingerprint
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.findings (
    id                 VARCHAR(32) PRIMARY KEY,
    scan_id            VARCHAR(32)  NOT NULL REFERENCES public.scans (id) ON DELETE CASCADE,
    rule_id            VARCHAR(32)  NOT NULL,
    title              VARCHAR(255) NOT NULL,
    severity           VARCHAR(16)  NOT NULL,
    confidence         VARCHAR(16)  NOT NULL,
    cwe                VARCHAR(32)  NOT NULL,
    owasp              VARCHAR(64)  NOT NULL,
    file               VARCHAR(512) NOT NULL,
    language           VARCHAR(32)  NOT NULL,
    line               INTEGER      NOT NULL,
    "column"           INTEGER      NOT NULL,
    code               TEXT         NOT NULL,
    message            TEXT         NOT NULL,
    why                TEXT         NOT NULL,
    fix_hint           TEXT         NOT NULL,
    fix_example        TEXT         NOT NULL,
    vuln_example       TEXT         NOT NULL,
    fingerprint        VARCHAR(32)  NOT NULL,
    tags_json          TEXT         NOT NULL,
    references_json    TEXT         NOT NULL,
    evidence_json      TEXT         NOT NULL,
    status             VARCHAR(16)  NOT NULL,
    -- provenance: automated | ai_suggested | pending_human_review |
    --             human_verified | human_false_positive | retest_required
    verification_state VARCHAR(24)  NOT NULL,
    verified_by_id     VARCHAR(32)      REFERENCES public.users (id) ON DELETE SET NULL,
    verified_at        TIMESTAMPTZ,
    note               TEXT
);
CREATE INDEX IF NOT EXISTS ix_findings_scan_id            ON public.findings (scan_id);
CREATE INDEX IF NOT EXISTS ix_findings_rule_id            ON public.findings (rule_id);
CREATE INDEX IF NOT EXISTS ix_findings_severity           ON public.findings (severity);
CREATE INDEX IF NOT EXISTS ix_findings_fingerprint        ON public.findings (fingerprint);
CREATE INDEX IF NOT EXISTS ix_findings_verification_state ON public.findings (verification_state);

-- Value domains guaranteed by the engine / API layer (schemas.Literal,
-- SEVERITIES, HUMAN_VERIFICATION_STATES) — enforced again at the database.
ALTER TABLE public.findings DROP CONSTRAINT IF EXISTS ck_findings_severity;
ALTER TABLE public.findings ADD CONSTRAINT ck_findings_severity
    CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info'));
ALTER TABLE public.findings DROP CONSTRAINT IF EXISTS ck_findings_status;
ALTER TABLE public.findings ADD CONSTRAINT ck_findings_status
    CHECK (status IN ('open', 'fixed', 'ignored', 'false-positive'));
ALTER TABLE public.findings DROP CONSTRAINT IF EXISTS ck_findings_verification_state;
ALTER TABLE public.findings ADD CONSTRAINT ck_findings_verification_state
    CHECK (verification_state IN ('automated', 'ai_suggested', 'pending_human_review',
                                  'human_verified', 'human_false_positive', 'retest_required'));

-- --------------------------------------------------------------------------- --
-- project_files — upload *metadata* only (payloads are analysed transiently)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.project_files (
    id                  VARCHAR(32) PRIMARY KEY,
    scan_id             VARCHAR(32)  NOT NULL REFERENCES public.scans (id) ON DELETE CASCADE,
    project_id          VARCHAR(32)  REFERENCES public.projects (id) ON DELETE SET NULL,
    user_id             VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    file_name           VARCHAR(255) NOT NULL,
    file_type           VARCHAR(100) NOT NULL,
    programming_language VARCHAR(100),
    file_size           BIGINT       NOT NULL,
    upload_type         VARCHAR(16)  NOT NULL,
    analysis_status     VARCHAR(50)  NOT NULL,
    uploaded_at         TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_project_files_scan_id    ON public.project_files (scan_id);
CREATE INDEX IF NOT EXISTS ix_project_files_project_id ON public.project_files (project_id);
CREATE INDEX IF NOT EXISTS ix_project_files_user_id    ON public.project_files (user_id);

-- --------------------------------------------------------------------------- --
-- reports — history of generated review reports
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.reports (
    id         VARCHAR(32) PRIMARY KEY,
    scan_id    VARCHAR(32)  NOT NULL REFERENCES public.scans (id) ON DELETE CASCADE,
    user_id    VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    title      VARCHAR(255) NOT NULL,
    format     VARCHAR(16)  NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_reports_scan_id    ON public.reports (scan_id);
CREATE INDEX IF NOT EXISTS ix_reports_user_id    ON public.reports (user_id);
CREATE INDEX IF NOT EXISTS ix_reports_created_at ON public.reports (created_at);

-- --------------------------------------------------------------------------- --
-- project_health_scores — score history per project
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.project_health_scores (
    id          VARCHAR(32) PRIMARY KEY,
    project_id  VARCHAR(32)     NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    scan_id     VARCHAR(32)     NOT NULL REFERENCES public.scans (id) ON DELETE CASCADE,
    score       INTEGER     NOT NULL,
    grade       VARCHAR(4)  NOT NULL,
    computed_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_project_health_scores_project_id  ON public.project_health_scores (project_id);
CREATE INDEX IF NOT EXISTS ix_project_health_scores_scan_id     ON public.project_health_scores (scan_id);
CREATE INDEX IF NOT EXISTS ix_project_health_scores_computed_at ON public.project_health_scores (computed_at);

-- --------------------------------------------------------------------------- --
-- scan_jobs — background job state; DB rows are the source of truth, Redis
-- only holds the transient queue entry and per-job locks
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.scan_jobs (
    id            VARCHAR(32) PRIMARY KEY,
    kind          VARCHAR(24)  NOT NULL,
    status        VARCHAR(16)  NOT NULL,
    owner_id      VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    project_id    VARCHAR(32)  REFERENCES public.projects (id) ON DELETE SET NULL,
    target        VARCHAR(512) NOT NULL,
    artifact_path VARCHAR(512),
    payload       TEXT         NOT NULL,
    attempts      INTEGER      NOT NULL,
    max_attempts  INTEGER      NOT NULL,
    error         TEXT,
    scan_id       VARCHAR(32)  REFERENCES public.scans (id) ON DELETE SET NULL,
    heartbeat_at  TIMESTAMP,
    created_at    TIMESTAMP    NOT NULL,
    updated_at    TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_scan_jobs_status   ON public.scan_jobs (status);
CREATE INDEX IF NOT EXISTS ix_scan_jobs_owner_id ON public.scan_jobs (owner_id);

-- ===== [5/16] 20261225135158_aegis_collaboration.sql =====
-- =========================================================================== --
-- AegisReview — migration 20261225135158: human review collaboration
--
-- Mirrors aegis/db.py: ReviewRequest, FindingVerification, ReviewMessage,
-- ProjectMessage. This is the platform's core differentiator — Layer C human
-- verification — where only an authorized Developer acting on an explicitly
-- assigned review request may confirm or reject a finding.
-- =========================================================================== --

-- --------------------------------------------------------------------------- --
-- review_requests — a user asking a real Developer to verify one scan
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.review_requests (
    id                    VARCHAR(32) PRIMARY KEY,
    scan_id               VARCHAR(32)  NOT NULL REFERENCES public.scans (id) ON DELETE CASCADE,
    project_id            VARCHAR(32)  REFERENCES public.projects (id) ON DELETE SET NULL,
    requester_id          VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    assigned_developer_id VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    status                VARCHAR(32)  NOT NULL,
    question              TEXT         NOT NULL,
    developer_summary     TEXT,
    created_at            TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ  NOT NULL DEFAULT now(),
    assigned_at           TIMESTAMPTZ,
    completed_at          TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_review_requests_scan_id       ON public.review_requests (scan_id);
CREATE INDEX IF NOT EXISTS ix_review_requests_project_id    ON public.review_requests (project_id);
CREATE INDEX IF NOT EXISTS ix_review_requests_requester_id  ON public.review_requests (requester_id);
CREATE INDEX IF NOT EXISTS ix_review_requests_assigned_developer_id  ON public.review_requests (assigned_developer_id);
CREATE INDEX IF NOT EXISTS ix_review_requests_status        ON public.review_requests (status);

DROP TRIGGER IF EXISTS trg_review_requests_touch ON public.review_requests;
CREATE TRIGGER trg_review_requests_touch
    BEFORE UPDATE ON public.review_requests
    FOR EACH ROW EXECUTE FUNCTION public.aegis_touch_updated_at();

-- --------------------------------------------------------------------------- --
-- finding_verifications — one Developer verdict per finding per review
-- (unique per (review, finding): re-review updates, never duplicates)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.finding_verifications (
    id                VARCHAR(32) PRIMARY KEY,
    review_request_id VARCHAR(32) NOT NULL REFERENCES public.review_requests (id) ON DELETE CASCADE,
    finding_id        VARCHAR(32) NOT NULL REFERENCES public.findings (id) ON DELETE CASCADE,
    reviewer_id       VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    verdict           VARCHAR(24) NOT NULL,
    notes             TEXT        NOT NULL,
    recommendation    TEXT        NOT NULL,
    severity_override VARCHAR(16),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_verification_per_review UNIQUE (review_request_id, finding_id)
);
CREATE INDEX IF NOT EXISTS ix_finding_verifications_review_request_id ON public.finding_verifications (review_request_id);
CREATE INDEX IF NOT EXISTS ix_finding_verifications_finding_id ON public.finding_verifications (finding_id);

DROP TRIGGER IF EXISTS trg_finding_verifications_touch ON public.finding_verifications;
CREATE TRIGGER trg_finding_verifications_touch
    BEFORE UPDATE ON public.finding_verifications
    FOR EACH ROW EXECUTE FUNCTION public.aegis_touch_updated_at();

ALTER TABLE public.finding_verifications DROP CONSTRAINT IF EXISTS ck_finding_verifications_verdict;
ALTER TABLE public.finding_verifications ADD CONSTRAINT ck_finding_verifications_verdict
    CHECK (verdict IN ('verified', 'false_positive', 'needs_more_info', 'not_reviewed'));

-- --------------------------------------------------------------------------- --
-- review_messages — conversation on a review request; is_internal notes are
-- staff-only and never returned to the requester
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.review_messages (
    id                VARCHAR(32) PRIMARY KEY,
    review_request_id VARCHAR(32) NOT NULL REFERENCES public.review_requests (id) ON DELETE CASCADE,
    author_id         VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    author_role       VARCHAR(16) NOT NULL,
    body              TEXT        NOT NULL,
    is_internal       BOOLEAN     NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_review_messages_review_request_id ON public.review_messages (review_request_id);

-- --------------------------------------------------------------------------- --
-- project_messages — project-scoped user <-> assigned-developer chat; read
-- receipt stamped when a non-author participant fetches the thread
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.project_messages (
    id          VARCHAR(32) PRIMARY KEY,
    project_id  VARCHAR(32)     NOT NULL REFERENCES public.projects (id) ON DELETE CASCADE,
    sender_id   VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    sender_role VARCHAR(16) NOT NULL,
    body        TEXT        NOT NULL,
    read_at     TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_project_messages_project_id ON public.project_messages (project_id);

-- ===== [6/16] 20261225135226_aegis_support_and_platform.sql =====
-- =========================================================================== --
-- AegisReview — migration 20261225135226: support, notifications, platform
--
-- Mirrors aegis/db.py: SupportTicket, TicketMessage, SystemNotification,
-- SystemLog, SupportedLanguage, ApiKey, ApiRequestLog.
--
-- Support permission restrictions (§16): Support staff may only work tickets
-- explicitly routed/assigned to them and read sanitized AI diagnostics —
-- never user source code, findings of unassigned projects, or API keys.
-- =========================================================================== --

DO $$
BEGIN
    CREATE TYPE ticketstatus AS ENUM ('OPEN', 'RESPONDED', 'FORWARDED', 'CLOSED');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

-- --------------------------------------------------------------------------- --
-- support_tickets — PDF §4.1.6; extended for the BYOK support workflow
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.support_tickets (
    id               VARCHAR(32) PRIMARY KEY,
    creator_id       VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    assigned_to_id   VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    developer_id     VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    subject          VARCHAR(255) NOT NULL,
    message          TEXT         NOT NULL,
    response         TEXT,
    status           ticketstatus NOT NULL,
    -- api_configuration | invalid_api_key | provider_connection |
    -- model_configuration | ai_review_failure | account | general
    category         VARCHAR(32)  NOT NULL DEFAULT 'general',
    -- sanitized provider error class — never key material
    error_category   VARCHAR(32),
    provider         VARCHAR(32),
    resolution_notes TEXT,
    resolved_at      TIMESTAMPTZ,
    created_at       TIMESTAMPTZ  NOT NULL,
    updated_at       TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_support_tickets_creator_id   ON public.support_tickets (creator_id);
CREATE INDEX IF NOT EXISTS ix_support_tickets_assigned_to_id  ON public.support_tickets (assigned_to_id);
CREATE INDEX IF NOT EXISTS ix_support_tickets_developer_id ON public.support_tickets (developer_id);
CREATE INDEX IF NOT EXISTS ix_support_tickets_created_at   ON public.support_tickets (created_at);
CREATE INDEX IF NOT EXISTS ix_support_tickets_status       ON public.support_tickets (status);

DROP TRIGGER IF EXISTS trg_support_tickets_touch ON public.support_tickets;
CREATE TRIGGER trg_support_tickets_touch
    BEFORE UPDATE ON public.support_tickets
    FOR EACH ROW EXECUTE FUNCTION public.aegis_touch_updated_at();

ALTER TABLE public.support_tickets DROP CONSTRAINT IF EXISTS ck_support_tickets_category;
ALTER TABLE public.support_tickets ADD CONSTRAINT ck_support_tickets_category
    CHECK (category IN ('api_configuration', 'invalid_api_key', 'provider_connection',
                        'model_configuration', 'ai_review_failure', 'account', 'general'));

-- --------------------------------------------------------------------------- --
-- ticket_messages — full user <-> support <-> developer thread
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.ticket_messages (
    id          VARCHAR(32) PRIMARY KEY,
    ticket_id   VARCHAR(32) NOT NULL REFERENCES public.support_tickets (id) ON DELETE CASCADE,
    author_id   VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    author_role VARCHAR(16) NOT NULL,
    body        TEXT        NOT NULL,
    is_internal BOOLEAN     NOT NULL DEFAULT false,
    created_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ticket_messages_ticket_id ON public.ticket_messages (ticket_id);
CREATE INDEX IF NOT EXISTS ix_ticket_messages_author_id ON public.ticket_messages (author_id);
CREATE INDEX IF NOT EXISTS ix_ticket_messages_created_at ON public.ticket_messages (created_at);

-- --------------------------------------------------------------------------- --
-- system_notifications — per-user bell feed (PDF analysis_notifications)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.system_notifications (
    id         VARCHAR(32)  PRIMARY KEY,
    user_id    VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    scan_id    VARCHAR(32)  REFERENCES public.scans (id) ON DELETE CASCADE,
    title      VARCHAR(100) NOT NULL,
    message    VARCHAR(500) NOT NULL,
    is_read    BOOLEAN      NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_system_notifications_user_id    ON public.system_notifications (user_id);
CREATE INDEX IF NOT EXISTS ix_system_notifications_scan_id    ON public.system_notifications (scan_id);
CREATE INDEX IF NOT EXISTS ix_system_notifications_created_at ON public.system_notifications (created_at);

-- --------------------------------------------------------------------------- --
-- system_logs — audit trail: actor, action, details, IP (PDF §4.1.7)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.system_logs (
    id         VARCHAR(32) PRIMARY KEY,
    actor_id   VARCHAR(32)  REFERENCES public.users (id) ON DELETE SET NULL,
    role       VARCHAR(16) NOT NULL,
    action     VARCHAR(80) NOT NULL,
    details    TEXT        NOT NULL,
    ip_address VARCHAR(45),
    created_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_system_logs_actor_id   ON public.system_logs (actor_id);
CREATE INDEX IF NOT EXISTS ix_system_logs_created_at ON public.system_logs (created_at);

-- --------------------------------------------------------------------------- --
-- supported_languages — admin-managed reference data (seeded from the engine
-- registry at boot by seed_supported_languages; idempotent)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.supported_languages (
    id              VARCHAR(32)  PRIMARY KEY,
    name            VARCHAR(100) NOT NULL UNIQUE,
    file_extensions VARCHAR(255) NOT NULL,
    enabled         BOOLEAN      NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_supported_languages_name ON public.supported_languages (name);

-- --------------------------------------------------------------------------- --
-- api_keys — customer keys for /api/v1; only SHA-256 hashes stored
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.api_keys (
    id           VARCHAR(32)  PRIMARY KEY,
    user_id      VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    name         VARCHAR(120) NOT NULL,
    key_prefix   VARCHAR(16)  NOT NULL,
    key_hash     VARCHAR(64)  NOT NULL UNIQUE,
    usage_count  INTEGER      NOT NULL,
    last_used_at TIMESTAMPTZ,
    revoked      BOOLEAN      NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_api_keys_user_id    ON public.api_keys (user_id);
CREATE INDEX IF NOT EXISTS ix_api_keys_key_prefix ON public.api_keys (key_prefix);
CREATE INDEX IF NOT EXISTS ix_api_keys_key_hash   ON public.api_keys (key_hash);
CREATE INDEX IF NOT EXISTS ix_api_keys_created_at ON public.api_keys (created_at);

-- --------------------------------------------------------------------------- --
-- api_request_log — one row per authenticated /api/v1 call
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.api_request_log (
    id          VARCHAR(32) PRIMARY KEY,
    user_id     VARCHAR(32)      REFERENCES public.users (id) ON DELETE CASCADE,
    api_key_id  VARCHAR(32)  REFERENCES public.api_keys (id) ON DELETE SET NULL,
    key_prefix  VARCHAR(16),
    method      VARCHAR(8)   NOT NULL,
    path        VARCHAR(255) NOT NULL,
    action      VARCHAR(64)  NOT NULL,
    scan_id     VARCHAR(32),
    status_code INTEGER      NOT NULL,
    created_at  TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_api_request_log_user_id    ON public.api_request_log (user_id);
CREATE INDEX IF NOT EXISTS ix_api_request_log_api_key_id ON public.api_request_log (api_key_id);
CREATE INDEX IF NOT EXISTS ix_api_request_log_scan_id    ON public.api_request_log (scan_id);
CREATE INDEX IF NOT EXISTS ix_api_request_log_created_at ON public.api_request_log (created_at);

-- ===== [7/16] 20261225135238_aegis_ai_byok.sql =====
-- =========================================================================== --
-- AegisReview — migration 20261225135238: AI (bring-your-own-key) integration
--
-- Mirrors aegis/db.py: UserAIProviderConfig, AIConnectionTest,
-- AIRecommendation.
--
-- Security invariants (enforced by the API layer, mirrored by the schema):
--   * encrypted_api_key holds a Fernet token — plaintext keys are NEVER
--     stored; writes fail closed when no encryption secret is configured.
--   * No endpoint returns the encrypted key or its decryption; the UI shows
--     key_tail / key_mask only.
--   * ai_connection_tests deliberately contains no key material and no raw
--     provider response — it is the row staff may read when helping a user.
--   * ai_recommendations keeps provenance separate: source='ai' rows are
--     always labelled as unverified suggestions and never presented as
--     confirmed vulnerabilities.
-- =========================================================================== --

-- --------------------------------------------------------------------------- --
-- user_ai_provider_configs — one per user (BYOK)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.user_ai_provider_configs (
    id                 VARCHAR(32)  PRIMARY KEY,
    user_id            VARCHAR(32)  NOT NULL UNIQUE REFERENCES public.users (id) ON DELETE CASCADE,
    provider           VARCHAR(32)  NOT NULL,
    custom_base_url    VARCHAR(512),
    model              VARCHAR(128) NOT NULL,
    encrypted_api_key  TEXT         NOT NULL,
    key_tail           VARCHAR(8)   NOT NULL,
    key_mask           VARCHAR(64)  NOT NULL,
    key_fingerprint    VARCHAR(64)  NOT NULL,
    is_enabled         BOOLEAN      NOT NULL,
    last_test_status   VARCHAR(32),
    last_error_category VARCHAR(32),
    last_tested_at     TIMESTAMPTZ,
    last_success_at    TIMESTAMPTZ,
    created_at         TIMESTAMPTZ  NOT NULL,
    updated_at         TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_user_ai_provider_configs_user_id ON public.user_ai_provider_configs (user_id);

DROP TRIGGER IF EXISTS trg_user_ai_provider_configs_touch ON public.user_ai_provider_configs;
CREATE TRIGGER trg_user_ai_provider_configs_touch
    BEFORE UPDATE ON public.user_ai_provider_configs
    FOR EACH ROW EXECUTE FUNCTION public.aegis_touch_updated_at();

-- --------------------------------------------------------------------------- --
-- ai_connection_tests — sanitized connection-test history (troubleshooting)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.ai_connection_tests (
    id               VARCHAR(32)  PRIMARY KEY,
    user_id          VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    provider         VARCHAR(32)  NOT NULL,
    model            VARCHAR(128) NOT NULL,
    status           VARCHAR(32)  NOT NULL,
    error_category   VARCHAR(32),
    http_status      INTEGER,
    latency_ms       INTEGER,
    model_available  BOOLEAN,
    trigger          VARCHAR(16)  NOT NULL,
    created_at       TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ai_connection_tests_user_id    ON public.ai_connection_tests (user_id);
CREATE INDEX IF NOT EXISTS ix_ai_connection_tests_created_at ON public.ai_connection_tests (created_at);

-- --------------------------------------------------------------------------- --
-- ai_recommendations — AI-review output per scan (provenance-labelled)
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS public.ai_recommendations (
    id          VARCHAR(32)  PRIMARY KEY,
    scan_id     VARCHAR(32)  NOT NULL REFERENCES public.scans (id) ON DELETE CASCADE,
    user_id     VARCHAR(32)  NOT NULL REFERENCES public.users (id) ON DELETE CASCADE,
    title       VARCHAR(255) NOT NULL,
    message     TEXT         NOT NULL,
    severity    VARCHAR(16)  NOT NULL,
    file        VARCHAR(512) NOT NULL,
    line        INTEGER      NOT NULL,
    -- 'ai' = suggestion from the user's provider; 'rule' = deterministic
    -- scanner finding. The UI labels these differently, always.
    source      VARCHAR(16)  NOT NULL,
    provider    VARCHAR(32),
    model       VARCHAR(128),
    fix_example TEXT,
    verified    BOOLEAN      NOT NULL DEFAULT false,
    created_at  TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ai_recommendations_scan_id    ON public.ai_recommendations (scan_id);
CREATE INDEX IF NOT EXISTS ix_ai_recommendations_user_id    ON public.ai_recommendations (user_id);
CREATE INDEX IF NOT EXISTS ix_ai_recommendations_created_at ON public.ai_recommendations (created_at);

ALTER TABLE public.ai_recommendations DROP CONSTRAINT IF EXISTS ck_ai_recommendations_source;
ALTER TABLE public.ai_recommendations ADD CONSTRAINT ck_ai_recommendations_source
    CHECK (source IN ('ai', 'rule'));
ALTER TABLE public.ai_recommendations DROP CONSTRAINT IF EXISTS ck_ai_recommendations_severity;
ALTER TABLE public.ai_recommendations ADD CONSTRAINT ck_ai_recommendations_severity
    CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info'));

-- ===== [8/16] 20261225135300_aegis_rbac_seed_refresh.sql =====
-- =========================================================================== --
-- AegisReview — migration 20261225135300: RBAC permission-matrix refresh
--
-- role_permissions is a *mirror* of the authoritative matrix in code
-- (aegis/db.py::ROLE_PERMISSIONS). The application never consults this table
-- for authorization decisions (aegis/security.py derives permissions from the
-- user's DB role server-side); it exists so the declared matrix is inspectable
-- and diffable in SQL. The hand-seeded 40-row matrix from 2026-12-23 predates
-- the BYOK/review permissions — this migration replaces it with the canonical
-- 66 rows. Values below are generated from the code, not transcribed.
-- =========================================================================== --

DELETE FROM public.role_permissions;
INSERT INTO public.role_permissions (id, role, permission) VALUES
    (md5('super_admin:users.read'), 'super_admin', 'users.read'),
    (md5('super_admin:users.create'), 'super_admin', 'users.create'),
    (md5('super_admin:users.update'), 'super_admin', 'users.update'),
    (md5('super_admin:users.delete'), 'super_admin', 'users.delete'),
    (md5('super_admin:users.suspend'), 'super_admin', 'users.suspend'),
    (md5('super_admin:projects.read'), 'super_admin', 'projects.read'),
    (md5('super_admin:projects.manage'), 'super_admin', 'projects.manage'),
    (md5('super_admin:projects.delete'), 'super_admin', 'projects.delete'),
    (md5('super_admin:scans.read'), 'super_admin', 'scans.read'),
    (md5('super_admin:scans.manage'), 'super_admin', 'scans.manage'),
    (md5('super_admin:reports.read'), 'super_admin', 'reports.read'),
    (md5('super_admin:tickets.manage'), 'super_admin', 'tickets.manage'),
    (md5('super_admin:api.customers.manage'), 'super_admin', 'api.customers.manage'),
    (md5('super_admin:api.keys.manage'), 'super_admin', 'api.keys.manage'),
    (md5('super_admin:api.usage.read'), 'super_admin', 'api.usage.read'),
    (md5('super_admin:platform.settings.manage'), 'super_admin', 'platform.settings.manage'),
    (md5('super_admin:audit_logs.read'), 'super_admin', 'audit_logs.read'),
    (md5('super_admin:ai.config.own'), 'super_admin', 'ai.config.own'),
    (md5('super_admin:ai.diagnostics.read'), 'super_admin', 'ai.diagnostics.read'),
    (md5('super_admin:tickets.ai_support'), 'super_admin', 'tickets.ai_support'),
    (md5('super_admin:tickets.assign'), 'super_admin', 'tickets.assign'),
    (md5('super_admin:reviews.request.own'), 'super_admin', 'reviews.request.own'),
    (md5('super_admin:reviews.perform'), 'super_admin', 'reviews.perform'),
    (md5('super_admin:reviews.manage'), 'super_admin', 'reviews.manage'),
    (md5('admin:users.read'), 'admin', 'users.read'),
    (md5('admin:users.update'), 'admin', 'users.update'),
    (md5('admin:users.delete'), 'admin', 'users.delete'),
    (md5('admin:users.suspend'), 'admin', 'users.suspend'),
    (md5('admin:projects.read'), 'admin', 'projects.read'),
    (md5('admin:projects.manage'), 'admin', 'projects.manage'),
    (md5('admin:projects.delete'), 'admin', 'projects.delete'),
    (md5('admin:scans.read'), 'admin', 'scans.read'),
    (md5('admin:scans.manage'), 'admin', 'scans.manage'),
    (md5('admin:reports.read'), 'admin', 'reports.read'),
    (md5('admin:tickets.manage'), 'admin', 'tickets.manage'),
    (md5('admin:tickets.ai_support'), 'admin', 'tickets.ai_support'),
    (md5('admin:tickets.assign'), 'admin', 'tickets.assign'),
    (md5('admin:api.keys.manage'), 'admin', 'api.keys.manage'),
    (md5('admin:api.usage.read'), 'admin', 'api.usage.read'),
    (md5('admin:platform.settings.manage'), 'admin', 'platform.settings.manage'),
    (md5('admin:audit_logs.read'), 'admin', 'audit_logs.read'),
    (md5('admin:ai.config.own'), 'admin', 'ai.config.own'),
    (md5('admin:ai.diagnostics.read'), 'admin', 'ai.diagnostics.read'),
    (md5('admin:reviews.request.own'), 'admin', 'reviews.request.own'),
    (md5('admin:reviews.perform'), 'admin', 'reviews.perform'),
    (md5('admin:reviews.manage'), 'admin', 'reviews.manage'),
    (md5('developer:projects.read'), 'developer', 'projects.read'),
    (md5('developer:projects.manage'), 'developer', 'projects.manage'),
    (md5('developer:scans.read'), 'developer', 'scans.read'),
    (md5('developer:scans.manage'), 'developer', 'scans.manage'),
    (md5('developer:reports.read'), 'developer', 'reports.read'),
    (md5('developer:tickets.ai_support'), 'developer', 'tickets.ai_support'),
    (md5('developer:ai.diagnostics.read'), 'developer', 'ai.diagnostics.read'),
    (md5('developer:ai.config.own'), 'developer', 'ai.config.own'),
    (md5('developer:reviews.perform'), 'developer', 'reviews.perform'),
    (md5('developer:reviews.request.own'), 'developer', 'reviews.request.own'),
    (md5('support:tickets.manage'), 'support', 'tickets.manage'),
    (md5('support:tickets.ai_support'), 'support', 'tickets.ai_support'),
    (md5('support:tickets.assign'), 'support', 'tickets.assign'),
    (md5('support:ai.diagnostics.read'), 'support', 'ai.diagnostics.read'),
    (md5('support:ai.config.own'), 'support', 'ai.config.own'),
    (md5('support:users.read'), 'support', 'users.read'),
    (md5('support:audit_logs.read'), 'support', 'audit_logs.read'),
    (md5('support:reviews.request.own'), 'support', 'reviews.request.own'),
    (md5('user:ai.config.own'), 'user', 'ai.config.own'),
    (md5('user:reviews.request.own'), 'user', 'reviews.request.own')
ON CONFLICT (id) DO NOTHING;

-- ===== [9/16] 20261225135309_aegis_rls.sql =====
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

-- ===== [10/16] 20261225135334_aegis_storage.sql =====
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

-- ===== [11/16] 20261225135942_aegis_type_alignment.sql =====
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

-- ===== [12/16] 20261225140246_aegis_index_names.sql =====
-- =========================================================================== --
-- AegisReview — migration 20261225140246: index-name alignment
--
-- Repair migration found by schema-parity checking: six indexes were created
-- with shortened names (and ticket_messages lacked its created_at index)
-- compared to the SQLAlchemy model-generated names. All affected tables are
-- empty, so the rename is instantaneous and safe.
-- =========================================================================== --

DROP INDEX IF EXISTS public.ix_finding_verifications_review;
CREATE INDEX IF NOT EXISTS ix_finding_verifications_review_request_id
    ON public.finding_verifications (review_request_id);

DROP INDEX IF EXISTS public.ix_finding_verifications_finding;
CREATE INDEX IF NOT EXISTS ix_finding_verifications_finding_id
    ON public.finding_verifications (finding_id);

DROP INDEX IF EXISTS public.ix_project_messages_project;
CREATE INDEX IF NOT EXISTS ix_project_messages_project_id
    ON public.project_messages (project_id);

DROP INDEX IF EXISTS public.ix_review_messages_review;
CREATE INDEX IF NOT EXISTS ix_review_messages_review_request_id
    ON public.review_messages (review_request_id);

DROP INDEX IF EXISTS public.ix_review_requests_assigned_dev;
CREATE INDEX IF NOT EXISTS ix_review_requests_assigned_developer_id
    ON public.review_requests (assigned_developer_id);

DROP INDEX IF EXISTS public.ix_support_tickets_assigned_to;
CREATE INDEX IF NOT EXISTS ix_support_tickets_assigned_to_id
    ON public.support_tickets (assigned_to_id);

DROP INDEX IF EXISTS public.ix_ticket_messages_ticket;
CREATE INDEX IF NOT EXISTS ix_ticket_messages_ticket_id
    ON public.ticket_messages (ticket_id);

DROP INDEX IF EXISTS public.ix_ticket_messages_author;
CREATE INDEX IF NOT EXISTS ix_ticket_messages_author_id
    ON public.ticket_messages (author_id);

CREATE INDEX IF NOT EXISTS ix_ticket_messages_created_at
    ON public.ticket_messages (created_at);

-- ===== [13/16] 20261227080227_aegis_storage_policy_fix.sql =====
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

-- ===== [14/16] 20261227080558_aegis_rls_enable_all_public_tables.sql =====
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

-- ===== [15/16] 20261227085423_aegis_developer_permissions_review.sql =====
-- =========================================================================== --
-- AegisReview — migration 20261227085423: developer permissions review
--
-- Developer Approval & Permission Management (2026-12-27):
--   1. developer_requests.requested_permissions — JSON list of catalog
--      permissions the applicant asked for (null = DEVELOPER role defaults).
--      Lifecycle gains `suspended` (approved <-> suspended) and `revoked`
--      (approved/suspended -> revoked; re-appliable) states on the existing
--      VARCHAR status column — no type change needed.
--   2. user_permissions — per-user grant/revoke overrides, written ONLY by
--      Super Admin approval/permission endpoints. Effective developer set =
--      role defaults +/- these rows; a suspended developer is reduced to
--      the plain-USER set (see aegis.db.effective_permissions).
--   3. developer_approval_events — append-only lifecycle audit trail
--      (submitted/approved/rejected/info_required/suspended/reactivated/
--      permissions_updated/revoked/resubmitted) with actor + reason.
--
-- RLS ENABLED on both new tables, no policies/grants for anon/authenticated
-- (deny-by-default via PostgREST — same posture as 20261225135309). Additive
-- only: no existing rows touched. Applied to production via Supabase
-- migration history (version 20261227085423) and verified in pg_class
-- (relrowsecurity=true on both new tables).
-- =========================================================================== --

ALTER TABLE public.developer_requests
    ADD COLUMN IF NOT EXISTS requested_permissions TEXT;

CREATE TABLE IF NOT EXISTS public.user_permissions (
    id VARCHAR(32) PRIMARY KEY,
    user_id VARCHAR(32) NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    permission VARCHAR(64) NOT NULL,
    effect VARCHAR(10) NOT NULL,
    granted_by_id VARCHAR(32) REFERENCES public.users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_user_permission UNIQUE (user_id, permission)
);
CREATE INDEX IF NOT EXISTS ix_user_permissions_user_id ON public.user_permissions (user_id);
CREATE INDEX IF NOT EXISTS ix_user_permissions_permission ON public.user_permissions (permission);

CREATE TABLE IF NOT EXISTS public.developer_approval_events (
    id VARCHAR(32) PRIMARY KEY,
    request_id VARCHAR(32) NOT NULL REFERENCES public.developer_requests(id) ON DELETE CASCADE,
    actor_id VARCHAR(32) REFERENCES public.users(id) ON DELETE SET NULL,
    action VARCHAR(40) NOT NULL,
    reason TEXT,
    details TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_dev_approval_events_request_id ON public.developer_approval_events (request_id);
CREATE INDEX IF NOT EXISTS ix_dev_approval_events_actor_id ON public.developer_approval_events (actor_id);
CREATE INDEX IF NOT EXISTS ix_dev_approval_events_action ON public.developer_approval_events (action);
CREATE INDEX IF NOT EXISTS ix_dev_approval_events_created_at ON public.developer_approval_events (created_at);

ALTER TABLE public.user_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.developer_approval_events ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.user_permissions, public.developer_approval_events FROM anon, authenticated;

-- ===== [16/16] 20261227120000_legal_consent_records.sql =====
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
