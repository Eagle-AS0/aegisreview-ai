# DEPLOYMENT — AegisReview AI (working summary)

Detailed guide: `docs/07-deployment.md` + `docs/11-auth-setup.md`. This page records the *current* deployment state and the open owner actions.

## How deploys happen

- GitHub → Vercel integration: merging a PR into `main` triggers a production deploy of the FastAPI app (`api/index.py` serverless entrypoint). Preview deploys build per-branch (they sit behind Vercel SSO and cannot be verified externally — do not claim preview verification).
- The agent cannot write Vercel env vars (API scope denied — verified). All env changes are **owner actions in the Vercel dashboard**.

## Current production state (verified 2026-12-24 via public endpoints)

- `https://aegisreview-ai.vercel.app/api/health` → v2.2.0, engine 2.0.0, rules 53, postgresql, `super_admin_exists: false`.
- BYOK live: `/api/ai/providers` returns the 6-provider catalogue, `mode: bring_your_own_key`, `encryption_available: true`.
- Human review (v2.3.0) is **not deployed yet** — it ships when the next PR merges.

## Owner actions outstanding

| Action | Effect |
|---|---|
| Set `SUPER_ADMIN_EMAIL` / `SUPER_ADMIN_PASSWORD` (+ `_NAME` optional) in Vercel project env | Closes the production super-admin gap; the app bootstraps the account on next boot (`ensure_admin_from_env`). |
| Set `USER_KEY_ENCRYPTION_KEY` (Fernet key; generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`) | Dedicated at-rest key for user AI keys instead of the SECRET_KEY HKDF fallback. |
| Register a GitHub OAuth app (for R-13 later) | Enables private-repo connection; callback `https://aegisreview-ai.vercel.app/api/auth/github/callback`. |

## Environment variables

Authoritative list with comments: `.env.example` at the repo root. Notables: `DATABASE_URL`, `SECRET_KEY`, `ACCESS_TOKEN_MINUTES`, `REFRESH_TOKEN_DAYS`, `ALLOW_REGISTRATION`, `CORS_ORIGINS`, `MAX_UPLOAD_MB`, `MAX_REPO_MB`, `SEED_DEMO` (never enable in prod), admin/super-admin bootstrap vars, OAuth app pairs, `SMTP_*`, `PUBLIC_ORIGIN`, `USER_KEY_ENCRYPTION_KEY`, `AI_USER_HOURLY_LIMIT`, `AI_TEST_HOURLY_LIMIT`, `AI_TIMEOUT_SECONDS`, `AI_MAX_FINDINGS`. The legacy `AI_ENABLED`/`AI_API_KEY`/`AI_BASE_URL`/`AI_MODEL` block is **deprecated and unused** since v2.2.0.

## Database migrations on deploy

v2.3.0's changes are additive (3 new tables + 3 new `findings` columns + re-seeded `role_permissions`); `init_db()`/`_ensure_schema()` apply them idempotently at boot on the existing Postgres. No data is dropped or rewritten. Back up before deploying anyway (standard rule).
