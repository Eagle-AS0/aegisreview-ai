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
