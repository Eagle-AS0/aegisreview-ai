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
                                     │ POSTGRES_URL (Supabase integration)
                                     ▼
                    ┌──────────────────────────────────────────┐
                    │ Supabase  (PostgreSQL, eu-west-1)        │
                    │ project ikmopfgsmifnsycpbtfe             │
                    └──────────────────────────────────────────┘
```

**One backend hosting solution:** the FastAPI app itself runs *on Vercel* as a
single Python serverless function (`api/index.py` imports the ASGI `app`).
There is no separate server to manage; Vercel runs the function per request
(up to `maxDuration: 300` seconds, region `fra1`).

## Vercel configuration (`vercel.json`)

```json
{
  "regions": ["fra1"],
  "buildCommand": "mkdir -p public/static && cp -r aegis/static/. public/static/ && cp aegis/static/landing.html public/index.html && cp aegis/static/index.html public/app.html",
  "functions": {
    "api/index.py": { "maxDuration": 300, "includeFiles": "{aegis/static/**,samples/**}" }
  }
}
```

- **Framework preset:** `fastapi` (Vercel detects `api/index.py` and runs it
  as a Python function; no custom rewrites — routes are served natively).
- **Build** only copies static files to `public/` so the CDN serves CSS/JS
  directly; the function bundles `aegis/` + `samples/` via `includeFiles`.
- **Entry point:** `api/index.py` → `from aegis.api.app import app`.

### Serverless adaptations in code

- **SQLite is not used in production** — the DB URL resolves as:
  explicit `DATABASE_URL` → `POSTGRES_URL` (Supabase integration) →
  absolute-path SQLite fallback (dev safety).
- **Git clone without a binary** — `dulwich` (pure Python) is used when the
  `git` executable is absent.
- **HOME isolation** — repo fetch isolates `HOME`/`XDG` dirs so the function
  never touches shared state.
- Static bootstrap: schema is created/extended on cold start
  (`_ensure_schema`), demo seed controlled by `SEED_DEMO`.

## Supabase configuration

- **Project:** `ikmopfgsmifnsycpbtfe` (region **eu-west-1**), managed
  PostgreSQL.
- **Connection:** provided to Vercel through the **Supabase integration**
  as the environment variable `POSTGRES_URL`. The password is stored inside
  the integration — it is never written into the repository.
- **Schema:** managed by the application itself at boot (additive
  `ALTER TABLE` migrations — see [03 — Database](03-database.md)).
- **SQL access:** Supabase dashboard → SQL editor for inspection.
- Note: Supabase **free-tier projects pause after 7 days of inactivity**;
  the first request after a pause wakes the database (cold start latency).

## Environment variables

Set in Vercel → Project → Settings → Environment Variables (names only —
never commit values):

| Variable | Required | Purpose | Example / default |
|---|---|---|---|
| `SECRET_KEY` | ✅ prod | JWT signing key (generate: `python -c "import secrets; print(secrets.token_urlsafe(48))"`) | — |
| `POSTGRES_URL` | ✅ prod | Supabase connection string (added by the integration, not by hand) | `postgresql://…` |
| `DATABASE_URL` | optional | Explicit DB URL; overrides the resolution above (used for self-hosted Postgres) | `postgresql+psycopg2://…` |
| `MAX_UPLOAD_MB` | optional | ZIP upload size cap | `5` |
| `MAX_REPO_MB` | optional | Repository clone size cap | `25` |
| `SEED_DEMO` | optional | Seed demo accounts on first boot — **local evaluation only, never production** | `false` |
| `ALLOW_REGISTRATION` | optional | Allow new sign-ups | `true` |
| `ACCESS_TOKEN_MINUTES` / `REFRESH_TOKEN_DAYS` | optional | Token lifetimes | `720` / `14` |
| `CORS_ORIGINS` | optional | Allowed origins (default all) | `*` |
| `AI_ENABLED`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`, `AI_TIMEOUT_SECONDS`, `AI_MAX_FINDINGS` | optional | AI review provider (off by default) | — |

`.env.example` in the repository root documents the same list for local
development. **No secret values belong in the repo** — `.env` is git-ignored.

## Local / alternative hosting

| Method | Command |
|---|---|
| Dev server | `python run.py` → http://localhost:8000 |
| Uvicorn directly | `uvicorn aegis.api.app:app --host 0.0.0.0 --port 8000` |
| Docker | `docker compose up` (see `docker-compose.yml`) |

Any host that can run an ASGI app works the same way (a single container with
`uvicorn` plus a Postgres URL) — Vercel is simply the hosted default.

## Deploying changes

1. Push to the `pdf-requirements-implementation` branch (never push `main`
   directly — open a PR and let the owner merge).
2. Vercel builds the pushed branch automatically (or create a deployment for
   the branch).
3. Verify with the E2E suite:
   `BASE_URL=https://aegisreview-ai.vercel.app python deploy/e2e.py`
