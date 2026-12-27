"""Application settings (pydantic-settings, env/.env driven)."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "AegisReview"
    API_PREFIX: str = "/api"
    VERSION: str = "2.6.0"

    # Resolved after instantiation: explicit DATABASE_URL env → POSTGRES_URL
    # (Vercel Supabase integration) → absolute-path sqlite fallback. The
    # sqlite default is absolute because serverless runtimes can change cwd
    # between import-time bootstrap and request handling.
    DATABASE_URL: str = ""
    # Crash-proof boot flags (set by aegis.db::_init_engine): when the
    # configured DATABASE_URL is malformed or unreachable, the app falls back
    # to a writable SQLite database instead of crashing at import (which
    # serverless renders as 500 FUNCTION_INVOCATION_FAILED on every route).
    # /api/health reports database_fallback=true + the sanitized reason.
    DATABASE_URL_FAILED: bool = False
    DATABASE_URL_ERROR: str = ""
    SECRET_KEY: str = ""          # generated per-process if unset (dev only)
    ACCESS_TOKEN_MINUTES: int = 720
    REFRESH_TOKEN_DAYS: int = 14

    # Empty by default: the shipped SPA is served same-origin by this app,
    # so no CORS grant is needed. Split-origin deployments must set this
    # explicitly (comma-separated exact origins). "*" is honoured only when
    # set deliberately — it must never be the silent production default.
    CORS_ORIGINS: str = ""

    # Redis (optional). When set, background scan jobs + rate limiting use
    # Redis; when empty the app falls back to in-process scanning and
    # in-memory rate limits so serverless deployments keep working unchanged.
    REDIS_URL: str = ""
    REDIS_KEY_PREFIX: str = "aegis"

    # Background job processing (scan queue). JOBS_DATA_DIR holds uploaded
    # artifacts only while their job is pending/running; it is cleaned up
    # after completion. The database — never Redis — is the source of truth.
    JOBS_DATA_DIR: str = ""
    JOB_MAX_ATTEMPTS: int = 3
    JOB_RETRY_BACKOFF_SECONDS: int = 30
    JOB_STALE_SECONDS: int = 1800        # heartbeat age before a job is requeued
    JOB_RETENTION_DAYS: int = 7

    # Observability: "plain" (default) or "json" structured logs.
    LOG_FORMAT: str = "plain"

    # limits
    MAX_UPLOAD_MB: int = 5
    MAX_REPO_MB: int = 25
    # ZIP hardening: maximum *files* per archive (zip-bomb / count-abuse guard;
    # per-member size is capped by MAX_REPO_MB, total by the upload limit).
    MAX_ZIP_FILES: int = 2000
    # Total decompressed bytes any one archive may write to scratch storage.
    # The compressed upload cap alone does not bound this (a 50 MB zip can
    # expand to gigabytes); every extraction path enforces this ceiling too.
    MAX_ZIP_EXTRACTED_MB: int = 100
    ALLOW_REGISTRATION: bool = True

    # demo data on first boot. OFF by default: seeding accounts with a
    # published password into production would hand anyone an admin login.
    # Opt in explicitly (SEED_DEMO=true) for local evaluation only.
    SEED_DEMO: bool = False

    # Bootstrap admin (production): when ADMIN_PASSWORD is set in the
    # server environment, an ADMIN account is guaranteed to exist on boot
    # (created if missing, promoted if present; its password is never
    # reset automatically). ADMIN_EMAIL defaults to admin@aegis.dev and
    # ADMIN_NAME to "Admin" — normally only ADMIN_PASSWORD is set.
    # Set it in Vercel → Project → Settings → Environment Variables
    # (Production), then redeploy.
    ADMIN_EMAIL: str = ""
    ADMIN_NAME: str = "Admin"
    ADMIN_PASSWORD: str = ""

    # Platform Super Admin (the owner). Set SUPER_ADMIN_EMAIL +
    # SUPER_ADMIN_PASSWORD in the server environment (Vercel → Settings →
    # Environment Variables → Production) and redeploy to promote/repair the
    # owner account to role=super_admin. Never commit these values. No-op
    # without a password. The Super Admin holds every platform permission and
    # is the recovery account — keep it secure and consider removing the env
    # vars after the password is set so panel changes persist.
    SUPER_ADMIN_EMAIL: str = ""
    SUPER_ADMIN_NAME: str = "Super Admin"
    SUPER_ADMIN_PASSWORD: str = ""

    # ------------------------------------------------------------------ #
    # OAuth providers (authorization-code flow, server-side only).
    # Secrets live here — never in frontend code. Empty = provider is
    # reported as "not configured" and its button is honestly disabled.
    # Redirect URI for every provider:
    #   {origin}/api/auth/oauth/{google|github|microsoft|apple}/callback
    # ------------------------------------------------------------------ #
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GITHUB_CLIENT_ID: str = ""
    GITHUB_CLIENT_SECRET: str = ""
    MICROSOFT_CLIENT_ID: str = ""
    MICROSOFT_CLIENT_SECRET: str = ""
    APPLE_CLIENT_ID: str = ""          # Services ID or App ID (bundle id)
    APPLE_CLIENT_SECRET: str = ""      # pre-generated client_secret, OR…
    APPLE_TEAM_ID: str = ""            # …generate it from a .p8 key:
    APPLE_KEY_ID: str = ""             #   team_id + key_id + private key
    APPLE_PRIVATE_KEY: str = ""        #   (PEM content, \n-escaped)

    # ------------------------------------------------------------------ #
    # Email (SMTP) — optional. When unconfigured the API answers honestly
    # ("email service not configured") instead of pretending mail was sent.
    # ------------------------------------------------------------------ #
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    # HTTP email transport (Resend API) — works where raw SMTP does not,
    # e.g. Vercel serverless functions block outbound SMTP ports. When set,
    # outbound email uses the Resend HTTP API instead of SMTP.
    RESEND_API_KEY: str = ""
    RESEND_FROM: str = ""
    # Absolute origin used only when building links inside emails
    # (reset / verify): https://aegisreview-ai.vercel.app or
    # http://127.0.0.1:8124 for local development.
    PUBLIC_ORIGIN: str = ""
    # When true (and SMTP is configured) new e-mail registrations must
    # verify their address before sign-in. Default off so existing flows
    # are unchanged.
    REQUIRE_EMAIL_VERIFICATION: bool = False

    @property
    def smtp_configured(self) -> bool:
        return bool(self.SMTP_HOST and self.SMTP_FROM)

    @property
    def email_configured(self) -> bool:
        """Any outbound-email transport available (SMTP or HTTP provider)."""
        return self.smtp_configured or bool(self.RESEND_API_KEY.strip())

    # ------------------------------------------------------------------ #
    # AI-assisted reviews — BRING YOUR OWN KEY (BYOK).
    #
    # AegisReview does not sell AI API access and does not call a
    # platform-owned provider key on a user's behalf. Each user stores their
    # OWN provider API key (encrypted at rest) in Settings → AI Provider,
    # and AI-assisted reviews are made with that key only. Usage and cost
    # belong to the user's own provider account.
    #
    # AI_TIMEOUT_SECONDS / AI_MAX_FINDINGS are operational limits that apply
    # to every provider call.
    #
    # USER_KEY_ENCRYPTION_KEY protects stored user keys at rest. Generate with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    # If unset, a key is derived from SECRET_KEY via HKDF. If neither is set,
    # key storage is refused outright — plaintext keys are never written.
    #
    # DEPRECATED: AI_ENABLED / AI_API_KEY / AI_BASE_URL / AI_MODEL used to
    # hold a single platform-owned key. They no longer enable AI reviews for
    # users (that would spend the platform's account). They are read only so
    # existing deployments can be told clearly that the behaviour changed.
    # ------------------------------------------------------------------ #
    AI_ENABLED: bool = False
    AI_API_KEY: str = ""
    AI_BASE_URL: str = "https://api.openai.com/v1"
    AI_MODEL: str = "gpt-4o-mini"
    AI_TIMEOUT_SECONDS: int = 30
    AI_MAX_FINDINGS: int = 25  # cap on recommendations accepted per review

    USER_KEY_ENCRYPTION_KEY: str = ""
    # Per-user guard rails for BYOK provider calls.
    AI_USER_HOURLY_LIMIT: int = 10        # AI reviews per user per hour
    AI_TEST_HOURLY_LIMIT: int = 30        # connection tests per user per hour

    @property
    def ai_configured(self) -> bool:
        """DEPRECATED platform-key check — kept for honest status reporting only."""
        return bool(self.AI_ENABLED and self.AI_API_KEY and self.AI_MODEL)

    @property
    def secret_key(self) -> str:
        """Signing key.

        If SECRET_KEY is unset we generate one and persist it beside the
        database (mode 0600) rather than minting a fresh key per process. A
        per-process key silently invalidates every session on restart, which
        looks like an auth bug to users and trains them to re-login blindly.
        On serverless filesystems the cwd is read-only, so /tmp is tried as
        the next candidate (stable for the life of a warm instance). In
        production set SECRET_KEY explicitly — without it, concurrent
        instances can still disagree and invalidate each other's tokens.
        """
        if not self.SECRET_KEY:
            import sys as _sys
            print("WARNING: SECRET_KEY env is unset; using a generated key "
                  "file. Set SECRET_KEY in production (see .env.example).",
                  file=_sys.stderr)
            for key_file in self._key_file_candidates():
                try:
                    if key_file.exists():
                        self.SECRET_KEY = key_file.read_text(encoding="utf-8").strip()
                        break
                except OSError:
                    continue
            if not self.SECRET_KEY:
                self.SECRET_KEY = secrets.token_urlsafe(48)
                for key_file in self._key_file_candidates():
                    try:
                        key_file.parent.mkdir(parents=True, exist_ok=True)
                        key_file.write_text(self.SECRET_KEY, encoding="utf-8")
                        os.chmod(key_file, 0o600)
                        break
                    except OSError:
                        continue  # read-only FS: try the next candidate
        return self.SECRET_KEY

    def _key_file(self) -> Path:
        if self.DATABASE_URL.startswith("sqlite"):
            # keep the key next to the sqlite file so the two move together
            db_path = Path(self.DATABASE_URL.split("///", 1)[-1])
            return db_path.parent / ".aegis_secret"
        return Path(".aegis_secret")

    def _key_file_candidates(self) -> list[Path]:
        """Where a generated key may live, best first (cwd, then /tmp)."""
        primary = self._key_file()
        tmp = Path("/tmp") / primary.name
        return [primary] if primary == tmp else [primary, tmp]

    @property
    def cors_origins(self) -> list[str]:
        if self.CORS_ORIGINS.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


def _resolve_database_url(s: Settings) -> None:
    """Explicit DATABASE_URL env wins; else the Vercel Supabase integration's
    POSTGRES_URL (sanitised for SQLAlchemy/psycopg2); else absolute sqlite."""
    if s.DATABASE_URL:
        return
    pg = os.environ.get("POSTGRES_URL", "")
    if pg:
        if pg.startswith("postgres://"):
            pg = "postgresql://" + pg[len("postgres://"):]
        base, _, qs = pg.partition("?")
        keep = [p for p in qs.split("&") if p.split("=")[0] in ("sslmode", "channel_binding")] if qs else []
        s.DATABASE_URL = base + (("?" + "&".join(keep)) if keep else "")
    else:
        s.DATABASE_URL = f"sqlite:///{Path(__file__).resolve().parent.parent / 'aegis.db'}"


settings = Settings()
_resolve_database_url(settings)
# Absolute origin for links inside e-mails. An explicit PUBLIC_ORIGIN always
# wins; on Vercel the project's production domain is provided automatically,
# so password-reset links work without a second manual env var.
if not settings.PUBLIC_ORIGIN:
    _vercel_prod = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "").strip()
    if _vercel_prod:
        settings.PUBLIC_ORIGIN = (
            _vercel_prod if _vercel_prod.startswith("http")
            else f"https://{_vercel_prod}"
        )
