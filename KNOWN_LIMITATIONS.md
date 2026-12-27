# Known Limitations

Current, honest boundaries of the system (updated 2026-12-27). Design
detail: `docs/`; audit trail: `PROJECT_AUDIT.md`.

## Deployment

- **The `buildCommand` fix is preview-verified, not yet production.** It
  is committed on `arena/f62f434b-aegisreview-ai` (PR #74; Vercel preview
  check SUCCESS, body behind SSO protection). Branches still carrying the
  497-char inline command (`arena/38483fe4-aegisreview-ai` @
  `7985084`/`18027aa`) will keep failing validation until they merge it
  and production redeploys from `main` after PR #74 merges.
- **Vercel dashboard state is unverified from this environment** — the
  connector token cannot read projects (scope denied) and the sandbox
  cannot reach `api.vercel.com`. Root directory, env-var presence, SSO and
  domain bindings must be confirmed in the dashboard. Repo-pinned
  `vercel.json` (framework/install/output/regions/functions/headers)
  overrides the risky settings, but env vars and domains are dashboard-only.
- Production runs **without Redis**: rate limits are per-process memory
  counters (serverless instances multiply effective budgets) and background
  scan jobs run inline within the 300 s function limit.
- Production DB identity has an open owner decision (PR-009 in
  `docs/PRODUCTION_RECOVERY_TRACKER.md`): which Supabase project prod
  should use. Schema drift is reconciled at boot regardless.

## Security model boundaries

- Authorization is enforced in the FastAPI layer; Supabase RLS is
  deny-by-default defense-in-depth (enabled on all 29 tables, only four
  restrictive SELECT policies), but the app's DB role is not row-level
  constrained (`FORCE RLS` off) — least-privilege of that role is assumed,
  not verified. Storage owner policies were verified/fixed live on
  2026-12-27 (migration `20261227080227`); the app still persists no blobs
  by design, so buckets remain provisioned-but-unused. RLS enablement on
  all public tables was likewise re-verified live on 2026-12-27 (29/29
  enabled; dynamic migration `20261227080558` plus `init_db` startup
  enforcement cover future/fresh-database tables) — the advisor's
  `rls_enabled_no_policy` INFO is expected under deny-by-default.
- Access tokens live in `localStorage`/`sessionStorage` (XSS ⇒ theft);
  a strict CSP is pending the inline-script extraction (see backlog).
- `X-Frame-Options: SAMEORIGIN` is sent alongside CSP
  `frame-ancestors 'none'`; browsers enforcing CSP apply the stricter rule.
- bcrypt truncates passwords at 72 bytes (documented in code; UI does not
  yet surface a byte ceiling).
- Rate limiting keys on `request.client.host`; behind the Vercel proxy
  this may not be the true client IP (backlog P1 #5).

## Platform & tooling

- Scanner output is deterministic rules only; AI suggestions are BYOK,
  labelled unverified, and never merged into deterministic verdicts.
- ZIP guard notes (`skipped_files`) are returned on the immediate upload
  response only; they are not persisted for later detail views.
- A malformed `DATABASE_URL` boots the app on a SQLite fallback (reported
  in `/api/health` as `database_fallback=true`) rather than fail-fast.
- Docker/Kubernetes/Terraform deployment paths exist in `deploy/` but are
  not the production path and are CI-validated only (manifests/format),
  not exercised live from this environment.

## Production configuration (2026-12-27 recovery)
- Production health depends on Vercel env (`DATABASE_URL`, `SECRET_KEY`, `SMTP_*`, `GOOGLE_*`); until set, `/api/health` → `config_warnings` flags them and auth returns 503 while the DB is on fallback. See `PRODUCTION_FAILURES.md`.
- Google sign-in cannot be production-verified until the OAuth client + console origins are configured by the project owner.
- Supabase Auth (GoTrue) is intentionally not the identity store; the app issues its own JWTs against `public.users`.
