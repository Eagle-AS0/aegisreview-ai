# 07 — Deployment

## Production topology

```
                    ┌──────────────────────────────────────────┐
 Browser ──────────►│ Vercel  (https://aegisreview-ai.vercel.app)│
                    │                                          │
                    │  • CDN: /  landing.html, /app  app.html  │
                    │         /static/*  CSS & JS              │
                    │  • Serverless function: api/index.py     │
                    │      └── FastAPI `app` (all /api/*, HTML)│
                    └────────────────┬─────────────────────────┘
                                     │ DATABASE_URL / POSTGRES_URL
                                     ▼
                    ┌──────────────────────────────────────────┐
                    │ PostgreSQL                               │
                    │ (Supabase project ikmopfgsmifnsycpbtfe   │
                    │  is the parity-verified cutover target — │
                    │  see the note below)                     │
                    └──────────────────────────────────────────┘
```

**One backend hosting solution:** the FastAPI app itself runs *on Vercel* as a
single Python serverless function (`api/index.py` imports the ASGI `app`).
There is no separate server to manage; Vercel runs the function per request
(up to `maxDuration: 300` seconds, region `fra1`).

### Database wiring — verified state (2026-12-25)

The deployed app reports `database_engine: postgresql`, but the audit
([`database/DATABASE_AUDIT.md`](database/DATABASE_AUDIT.md), finding F1)
could **not** confirm that production actually talks to the Supabase project:
the project's tables received zero application writes, and the automation
token cannot read Vercel env vars. What **is** verified:

- The Supabase project is **schema-complete and parity-verified** (28 tables +
  legacy `admins`, 47 FKs, RLS deny-by-default, 4 private storage buckets,
  10 applied migrations — zero schema drift vs the models).
- The DB resolution chain in the code is explicit `DATABASE_URL` →
  `POSTGRES_URL` (Supabase integration) → SQLite fallback.
- The runbook to point production at Supabase (export first, switch the env
  var, verify `/api/health`, rollback plan) is
  [`database/DATABASE_MIGRATIONS.md` §4](database/DATABASE_MIGRATIONS.md) —
  it is an owner action because it requires reading/writing Vercel env vars.

## Vercel configuration (`vercel.json`)

```json
{
  "framework": "fastapi",
  "installCommand": "pip install -r requirements.txt",
  "outputDirectory": "public",
  "regions": ["fra1"],
  "buildCommand": "bash scripts/vercel_build.sh",
  "functions": {
    "api/index.py": { "maxDuration": 300, "includeFiles": "{aegis/static/**,aegis/pages/**,samples/**}" }
  }
}
```

- **Framework preset:** `fastapi`, pinned in `vercel.json` (it overrides
  Project Settings, so a recreated project or dashboard change cannot
  silently drift the preset, install command, or output directory —
  the failure class behind the stale-domain incident). Vercel detects
  `api/index.py` and runs it as a Python function; no custom rewrites —
  routes are served natively (rewrites actively broke `/app`/`/admin`
  once; see `tests/test_admin_route.py`).
- **Build** runs `scripts/vercel_build.sh` (kept out of `vercel.json`
  because the schema caps `buildCommand` at 256 chars — an inline
  497-char version failed deployments at `18027aa`/`7985084`): it copies
  static files to `public/` (the pinned `outputDirectory`) so the CDN
  serves CSS/JS directly and stamps `?v=<git sha>` cache-busting URLs
  into the staged HTML shells; the function bundles `aegis/` +
  `samples/` via `includeFiles`.
- **Entry point:** `api/index.py` → `from aegis.api.app import app`.
- **Static caching:** JS/CSS filenames are unhashed, so they are served
  `max-age=0, must-revalidate` (stale bundles after a deploy were PR-005);
  images keep `max-age=3600, stale-while-revalidate=86400`.
- **Uploads:** `.vercelignore` excludes tests/docs/screenshots/etc. from
  CLI deployments and re-lists the secret patterns (`.env*`, `*.db`,
  `.aegis_secret`) because it replaces `.gitignore` for uploads.

### Serverless adaptations in code

- **DB URL resolution** — explicit `DATABASE_URL` → `POSTGRES_URL` (Supabase
  integration, `postgres://` rewritten to `postgresql://`) → absolute-path
  SQLite fallback (dev safety).
- **Git clone without a binary** — `dulwich` (pure Python) is used when the
  `git` executable is absent.
- **HOME isolation** — repo fetch isolates `HOME`/`XDG` dirs so the function
  never touches shared state.
- **Static bootstrap:** schema is created/extended additively on cold start
  (`init_db` → `create_all` + `_ensure_schema` + indexes + RBAC seed —
  idempotent); demo seed controlled by `SEED_DEMO` (off by default).

## Supabase configuration

- **Project:** `ikmopfgsmifnsycpbtfe` (region **eu-west-1**, PostgreSQL 17),
  managed PostgreSQL.
- **Connection:** provided to Vercel through the **Supabase integration** as
  `POSTGRES_URL`. The password is stored inside the integration — it is never
  written into the repository.
- **Schema:** managed by **versioned migrations** in `supabase/migrations/`
  (10 applied on 2026-12-25: identity, projects/scans, collaboration,
  support/platform, AI/BYOK, RBAC seed, RLS, storage, type alignment, index
  names). The app's boot-time `_ensure_schema` remains as an additive safety
  net and must never be used to *replace* migrations —
  see [`database/DATABASE_MIGRATIONS.md`](database/DATABASE_MIGRATIONS.md).
- **Security posture:** RLS enabled on every table with deny-by-default for
  the REST roles (the backend authorizes everything server-side);
  `anon`/`authenticated` cannot create schema objects; storage buckets are
  private with owner-scoped policies —
  see [`database/RLS_SECURITY.md`](database/RLS_SECURITY.md) and
  [`database/STORAGE_ARCHITECTURE.md`](database/STORAGE_ARCHITECTURE.md).
- **SQL access:** Supabase dashboard → SQL editor; the parity-check queries
  are in [`database/DATABASE_MIGRATIONS.md` §5](database/DATABASE_MIGRATIONS.md).
- Note: Supabase **free-tier projects pause after 7 days of inactivity**;
  the first request after a pause wakes the database (cold start latency).

## Environment variables

Set in Vercel → Project → Settings → Environment Variables (names only —
never commit values):

| Variable | Required | Purpose | Example / default |
|---|---|---|---|
| `SECRET_KEY` | ✅ prod | JWT signing key (generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"`) | generated & persisted beside sqlite (dev only) |
| `DATABASE_URL` | optional | Explicit DB URL; overrides the resolution chain (used for self-hosted Postgres) | `postgresql://…` |
| `POSTGRES_URL` | ✅ prod (or DATABASE_URL) | Supabase connection string (added by the integration, not by hand) | `postgres://…` |
| `ADMIN_PASSWORD` (+ `ADMIN_EMAIL`, `ADMIN_NAME`) | recommended | Guarantees an ADMIN account on boot (created or promoted; password never auto-reset) | `ADMIN_EMAIL` defaults to `admin@aegis.dev` |
| `SUPER_ADMIN_EMAIL` + `SUPER_ADMIN_PASSWORD` | recommended | Creates/promotes the platform Super Admin (the owner & recovery account) | — |
| `USER_KEY_ENCRYPTION_KEY` | recommended | Fernet key encrypting user BYOK AI keys at rest (unset → HKDF from `SECRET_KEY`; **plaintext keys are never stored**) | generate: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `MAX_UPLOAD_MB` | optional | ZIP upload size cap | `5` |
| `MAX_REPO_MB` | optional | Repository clone size cap | `25` |
| `SEED_DEMO` | optional | Seed demo accounts on first boot — **local evaluation only, never production** | `false` |
| `ALLOW_REGISTRATION` | optional | Allow new sign-ups | `true` |
| `ACCESS_TOKEN_MINUTES` / `REFRESH_TOKEN_DAYS` | optional | Token lifetimes | `720` / `14` |
| `CORS_ORIGINS` | optional | Exact allowed origins for split-origin deployments; empty (default) = same-origin only | `` |
| `REDIS_URL` | optional | Background scan jobs + rate limiting; empty = in-process (serverless default). **Never the source of truth — the DB is** | — |
| `JOBS_DATA_DIR`, `JOB_MAX_ATTEMPTS`, `JOB_RETRY_BACKOFF_SECONDS`, `JOB_STALE_SECONDS`, `JOB_RETENTION_DAYS` | optional | Transient upload staging + queue behaviour (`7`-day job retention) | — |
| `LOG_FORMAT` | optional | `plain` or `json` structured logs | `plain` |
| `GOOGLE_/GITHUB_/MICROSOFT_/APPLE_ CLIENT_ID`+`_SECRET` (and `APPLE_TEAM_ID`/`APPLE_KEY_ID`/`APPLE_PRIVATE_KEY`) | optional | OAuth providers, server-side only; unconfigured providers are honestly reported as such | — |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `PUBLIC_ORIGIN`, `REQUIRE_EMAIL_VERIFICATION` | optional | Email (verification, password reset); unconfigured → the API answers honestly | — |
| `AI_TIMEOUT_SECONDS`, `AI_MAX_FINDINGS`, `AI_USER_HOURLY_LIMIT`, `AI_TEST_HOURLY_LIMIT` | optional | BYOK AI operational limits (per-user keys only) | `30` / `25` / `10` / `30` |
| `AI_ENABLED`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL` | — | **Deprecated** platform-owned key; no longer enables AI for users (kept so deployments get an honest status) | off |

`.env.example` in the repository root documents the same list for local
development. **No secret values belong in the repo** — `.env` is git-ignored.

## Local / alternative hosting

| Method | Command |
|---|---|
| Dev server | `python run.py` → http://localhost:8000 |
| Uvicorn directly | `uvicorn aegis.api.app:app --host 0.0.0.0 --port 8000` |
| Docker | `docker compose up` (see `docker-compose.yml`) |

Any host that can run an ASGI app works the same way (a single container with
`uvicorn` plus a Postgres URL) — Vercel is simply the hosted default. Local
dev needs **zero** infrastructure: no DATABASE_URL → SQLite, Redis unset →
in-process jobs. AegisReview stays 100% web-based for end users and devs.

## Deploying changes

1. Push to a feature branch (never push `main` directly — open a PR and let
   the owner merge).
2. Vercel builds the pushed branch automatically (or create a deployment for
   the branch).
3. Verify with the E2E suite:
   `BASE_URL=https://aegisreview-ai.vercel.app python deploy/e2e.py`
4. If the change touched models: add/adjust a migration in the same PR and
   run the parity check
   (`python scripts/schema_manifest.py --dump` + the queries in
   [`database/DATABASE_MIGRATIONS.md` §5](database/DATABASE_MIGRATIONS.md)).
