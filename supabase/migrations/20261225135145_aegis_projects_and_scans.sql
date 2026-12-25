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
