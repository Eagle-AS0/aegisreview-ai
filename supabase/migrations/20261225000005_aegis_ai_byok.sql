-- =========================================================================== --
-- AegisReview — migration 20261225000005: AI (bring-your-own-key) integration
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
