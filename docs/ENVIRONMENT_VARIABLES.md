# Environment Variable Reference

Everything arrives via environment variables (Vercel → Settings → Environment
Variables; or `.env` for Docker Compose / local runs). **No secrets are ever
committed to the repository or baked into images.** Template: `.env.example`.

## Required (production)

| Variable | Purpose | Notes |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection (Supabase) | falls back to `POSTGRES_URL` (Vercel integration), then to a local SQLite file for dev |
| `SECRET_KEY` | JWT signing + Fernet key derivation for BYOK key vault | generate: `python -c "import secrets;print(secrets.token_urlsafe(48))"`; rotating it invalidates sessions and encrypted keys |

## Bootstrap (exactly one Super Admin)

| Variable | Purpose |
|---|---|
| `SUPER_ADMIN_EMAIL` / `SUPER_ADMIN_PASSWORD` | the platform owner account, created/promoted server-side at boot; never defaults, never committed |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` / `ADMIN_NAME` | optional admin bootstrap (defaults to `admin@aegis.dev` when only the password is set) |
| `SUPER_ADMIN_NAME` | display name for the Super Admin |

## Background jobs & Redis (all optional)

| Variable | Default | Purpose |
|---|---|---|
| `REDIS_URL` | *(empty)* | enables the job queue + Redis rate limits. Empty = inline scans + in-memory limits (Vercel default) |
| `REDIS_KEY_PREFIX` | `aegis` | namespace for all Redis keys |
| `JOBS_DATA_DIR` | `./job_artifacts` (`/data/jobs` in images) | transient artifact storage, cleaned after completion |
| `JOB_MAX_ATTEMPTS` | `3` | retries before a job is marked dead |
| `JOB_RETRY_BACKOFF_SECONDS` | `30` | exponential backoff base (30 s · 2ⁿ) |
| `JOB_STALE_SECONDS` | `1800` | heartbeat age before a running job is requeued (crash recovery) |
| `JOB_RETENTION_DAYS` | `7` | finished/dead job pruning |

## OAuth providers (all optional — buttons hidden while unset)

`GOOGLE_CLIENT_ID/SECRET` · `GITHUB_CLIENT_ID/SECRET` ·
`MICROSOFT_CLIENT_ID/SECRET` · `APPLE_CLIENT_ID` + `APPLE_CLIENT_SECRET` **or**
`APPLE_TEAM_ID` + `APPLE_KEY_ID` + `APPLE_PRIVATE_KEY` — see
`docs/OAUTH_CONFIGURATION.md` for callback URLs.

## Limits & product behaviour

| Variable | Default | Purpose |
|---|---|---|
| `MAX_UPLOAD_MB` | `5` | single-file upload cap (ZIP gets 10×) |
| `MAX_REPO_MB` | `25` | per-file cap inside archives / repo clones |
| `ALLOW_REGISTRATION` | `true` | first registered account on an empty DB becomes admin |
| `SEED_DEMO` | `false` | demo accounts — **never in production** |
| `AI_USER_HOURLY_LIMIT` | `10` | AI review calls per user per hour |
| `ACCESS_TOKEN_MINUTES` / `REFRESH_TOKEN_DAYS` | `720` / `14` | session lifetimes |
| `CORS_ORIGINS` | _(empty)_ | exact origins for split-origin deployments; empty = same-origin only. Never `*` in production |
| `REQUIRE_EMAIL_VERIFICATION` | `false` | enforce verification when SMTP is configured |

## Observability

| Variable | Default | Purpose |
|---|---|---|
| `LOG_FORMAT` | `plain` | `json` enables structured logs (one JSON object per line; request IDs ride the `X-Request-ID` header) |
| SMTP_* (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`) | *(empty)* | e-mail verification/reset; the UI says plainly when unset |

## OAuth/E2E test suites and CI share these with throwaway values only.
