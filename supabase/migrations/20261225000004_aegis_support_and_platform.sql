-- =========================================================================== --
-- AegisReview — migration 20261225000004: support, notifications, platform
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
