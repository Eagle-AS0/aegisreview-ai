# PRODUCTION FAILURES — incident log (2026-12-27)

## PF-01 — Production running on ephemeral SQLite (DATABASE_URL stale)
- **Status:** BLOCKED on user configuration (code mitigations shipped)
- **Symptoms:** "Admin login breaks", accounts/data vanish, forgot-password
  never arrives, intermittent logouts.
- **Evidence:** live `GET https://aegisreview-ai.vercel.app/api/health`
  (2026-12-27T12:46Z): `database_engine: "sqlite"`, `database_fallback: true`,
  reason `FATAL: password authentication failed` against pooler host for
  project ref `koidvejsmviqocbkclgr` (us-east-1).
- **Root cause:** Vercel `DATABASE_URL` (Production) points to a *different*
  Supabase project than the canonical `ikmopfgsmifnsycpbtfe` (eu-west-1),
  and its password no longer authenticates. `aegis/db.py::_init_engine`
  catches the probe failure and falls back to `/tmp/aegis-fallback.db`
  instead of crashing (by design, so health stays up) — which silently
  turned production into an empty, ephemeral database.
- **Impact:** No real admin/user rows visible to the deployed app; every
  registration/reset lived only until the next cold start.
- **Fix (user, ~5 minutes):**
  1. Supabase dashboard → project `ikmopfgsmifnsycpbtfe` → Settings →
     Database → reset database password if unknown to you.
  2. `postgresql://postgres.ikmopfgsmifnsycpbtfe:<PASSWORD>@aws-1-eu-west-1.pooler.supabase.com:6543/postgres?sslmode=require`
  3. Vercel → aegisreview-ai → Settings → Environment Variables →
     Production (+ Preview): set/replace `DATABASE_URL` with the above.
     Delete any stale `POSTGRES_URL` pointing at the old project, or set it
     consistently (app prefers `DATABASE_URL`).
  4. Redeploy; confirm `/api/health` shows `database_engine: postgresql`,
     `database_fallback: false`, no `database_fallback` in `config_warnings`.
- **Code mitigations shipped:** auth writes return honest 503 while the
  fallback is active (`require_real_db`), health scrubs the DSN host and
  emits `config_warnings`. After deploy, auth will 503 loudly until the env
  fix lands — that is intentional.
- **Open question for the owner:** does the old project
  (`koidvejsmviqocbkclgr`) hold real end-user data? It is not visible from
  the connected Supabase account (only `ikmopfgsmifnsycpbtfe` is listed).
  If it does, reset *its* DB password instead and keep its URL — but then
  this repo's migrations 2026122708* (storage/RLS/developer-permissions)
  must be applied there too. **Do not run both projects as "production".**

## PF-02 — `SECRET_KEY` unset → per-instance signing keys
- **Status:** Code mitigated; env fix pending (same Vercel settings visit)
- **Symptoms:** Random logouts; reset links that "expire" immediately on
  another instance.
- **Root cause:** `config.secret_key` generates+persist​s a key file; on
  Vercel the cwd is read-only so each cold start minted a fresh key.
- **Fix:** `/tmp` candidate added in code. Still set
  `SECRET_KEY=<python -c "import secrets;print(secrets.token_urlsafe(48))">`
  in Vercel Production+Preview. Health warns via `secret_key_unset`.

## PF-03 — Forgot-password dead (two stacked causes)
- **Status:** Code fixed + locally verified; production needs SMTP env
- **Causes:** (a) PF-01 ephemeral DB; (b) `email_ready()` required
  `PUBLIC_ORIGIN` — unset → "not configured", no mail sent even with SMTP
  configured (reproduced locally 2026-12-27).
- **Fix shipped:** origin derived per-request (PUBLIC_ORIGIN → Vercel
  production URL → request host). Regression tests added.
- **Remaining:** set `SMTP_HOST/PORT/USER/PASSWORD/FROM` in Vercel
  (any SMTP provider; Supabase's own mailer does not send app mail).
  `PUBLIC_ORIGIN=https://aegisreview-ai.vercel.app` recommended to pin the
  canonical domain in links.

## PF-04 — SPA locked Super Admin out of the admin console
- **Status:** FIXED + jsdom-verified (`tests/ui/assert_superadmin_spa.js`)
- **Root cause:** `ROLE_HOME`/`ROLE_NAV` lacked `super_admin`; `renderAdmin`
  guard accepted only `admin`. Backend always authorized correctly — the
  owner simply couldn't reach the screen. Deploys with this fix once PR #81
  merges.

## PF-05 — Supabase Auth redirect config pointed at localhost
- **Status:** FIXED 2026-12-27 via connector (`update_auth_config`)
- `site_url` was `http://localhost:3000`, allowlist empty. Now
  `https://aegisreview-ai.vercel.app` + explicit allowlist. (App auth does
  not depend on GoTrue today; config corrected for completeness/future use.)

## PF-06 — Google sign-in appears absent in production
- **Status:** Code complete; configuration BLOCKED on user
- Buttons render only when the server reports the provider configured
  (`/api/auth/oauth/providers`). With no `GOOGLE_CLIENT_ID/SECRET` in
  Vercel, no button — correctly honest, but indistinguishable from "not
  implemented" to users.
- **Fix:** create/rotate a Google OAuth Web client; set
  `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` in Vercel; Authorized
  JavaScript origins: `https://aegisreview-ai.vercel.app`;
  Authorized redirect URI:
  `https://aegisreview-ai.vercel.app/api/auth/oauth/google/callback`.
  Never reuse a previously exposed secret. Steps: `docs/11-auth-setup.md`.

## PF-07 — Vercel buildCommand >256 chars (historical, resolved)
- **Status:** RESOLVED (PR #74). Logic lives in `scripts/vercel_build.sh`;
  `buildCommand` is 28 chars. Regression-tested. Recorded here so the
  failure mode is not reintroduced: never inline long shell in `vercel.json`.
