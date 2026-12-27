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
