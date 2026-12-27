# PRODUCTION FAILURES — live incident register

Each entry: exact location → root cause → user impact → required solution →
status → verification evidence. Updated 2026-12-27T12:50Z.

---

## PF-1 · P0 · Production is running on a throwaway SQLite database (RIGHT NOW)

- **Exact location:** Vercel project `aegisreview-ai` → env var `DATABASE_URL`
  (production target). Live proof: `GET /api/health` (2026-12-27T12:47Z)
  reports `database_engine: "sqlite"`, `database_fallback: true` with reason
  `OperationalError … postgresql://postgres.koidvejsmviqocbkclgr:***@
  aws-2-us-east-1.pooler.supabase.com:6543/postgres … FATAL: password
  authentication failed`.
- **Root cause:** the `DATABASE_URL` password was changed/replaced incorrectly
  — Postgres itself answered and **rejected the credential** (network/TLS
  fine, auth refused). The app then failed over to its designed SQLite
  fallback (fresh, empty, per-instance ephemeral).
- **User impact:** **every real account is unreachable** — admin login fails
  (accounts live in the real DB), all projects/scans/findings invisible,
  anything created now is written to a throwaway file that vanishes. This is
  the direct cause of "Admin login breaks".
- **Required solution (owner, ~2 minutes):**
  1. Supabase dashboard → project `koidvejsmviqocbkclgr` → Database →
     **Connection string → URI** → copy it (or reset the database password).
  2. Vercel → Settings → Environment Variables → `DATABASE_URL` → paste the
     full URI (password URL-encoded — the dashboard string is pre-encoded).
  3. Redeploy.
- **Verification I will run:** `/api/health` must show
  `database_fallback:false` + `database_host_domain: pooler.supabase.com`
  (koidvejsmviqocbkclgr pooler); then admin login with the real account.
- **Status: BLOCKED on owner action.** No code change required — the
  fallback design did exactly its job (app stayed up, honest health).

## PF-2 · P1 · Fresh builds not reaching the public domain (deploys #69–#87)

- **Location:** Vercel deployments vs. the `aegisreview-ai.vercel.app` alias.
- **Root cause chain:** (a) inlined 497-char `buildCommand` failed schema
  validation for every deploy after #69 — **fixed** (PR #73/#74, external
  build script); (b) `ssoProtection=all_except_custom_domains` stops
  auto-aliasing of the default production domain (2026-12-26 diagnosis;
  PR-012) — **fix staged** in `repair-domain.yml` but the Vercel token
  returns `forbidden, saml:true` (scope loss), so the repair cannot run.
- **User impact:** prod may serve the pre-#66 build (missing the Google
  button upgrade, security headers, cache-busting).
- **Required solution (owner, one toggle):** Vercel → Settings →
  Deployment Protection → **"Only Preview Deployments"** → redeploy. (Or
  provide a fresh token → I run `repair-domain.yml`.)
- **Status: BLOCKED on owner action** (verification: `e2e-prod.yml` fresh-
  build marker + `/api/health` fields).

## PF-3 · P1 · Google Sign-In inactive in production

- **Location:** `GOOGLE_CLIENT_ID` missing from Vercel env (probe:
  `/api/auth/oauth/providers` → `google:false`).
- **Root cause:** configuration not yet applied. Vercel env-write denied for
  the automation twice (connector + token; PR-012/PR-018). Code is complete,
  tested (37 OAuth tests) and live-verified on the preview with the **real
  client ID** the owner provided.
- **User impact:** "Continue with Google" honestly hidden; email/password
  unaffected.
- **Required solution:** owner pastes `GOOGLE_CLIENT_ID` (documented in
  `docs/GOOGLE_AUTH_SETUP.md` §9) + adds the authorized JS origin in Google
  Cloud → redeploy.
- **Status: BLOCKED on owner action.**

## PF-4 · P1 · Forgot-password email delivery inactive in production

- **Location:** no email transport in prod env (probe: forgot endpoint
  answers honestly).
- **Root cause:** `RESEND_API_KEY`/`SMTP_*` not configured. Flow proven
  end-to-end locally (branded email captured → token → reset → old password
  401 / new 200; PR-019). Also: raw SMTP is blocked on Vercel — Resend HTTP
  transport is the supported path.
- **Required solution:** owner sets `RESEND_API_KEY` (+`RESEND_FROM`) →
  redeploy. Meanwhile Admin console reset works without email.
- **Status: BLOCKED on owner action.**

## PF-5 · RESOLVED · Security incident: super-admin credentials in git history

- Removed from the pipeline (PR #76); hygiene tests pin the rule; the
  password remains valid on prod until the owner updates
  `SUPER_ADMIN_PASSWORD` (bootstrap re-syncs from env — see PR-015).

## PF-6 · RESOLVED · vercel.json buildCommand schema failure

- Fixed via external build script (PR #73; parallel-session PR #74
  converged). CI green. Delivery to the domain still governed by PF-2.

---

## Addendum — PR #81 recovery audit detail (2026-12-27)

Detailed findings from the parallel recovery session, merged into this canonical document to avoid divergent duplicates (root-level copies removed).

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

## PF-1 update (2026-12-27) — owner decision recorded

Canonical production project confirmed by the owner as `koidvejsmviqocbkclgr` (us-east-1). Remediation is dashboard-only because the Arena connectors cannot access that project (Supabase 403) or write Vercel env vars (token denied): rotate exposed credentials, apply `supabase/bootstrap_prod_koidve.sql` if the schema is absent, correct Vercel `DATABASE_URL`, merge PR #81, redeploy, and verify `/api/health`. See the owner-decision section in `DATABASE_AUDIT.md`.
