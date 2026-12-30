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

## PF-7 · RESOLVED · Vercel production deployment stuck "pending" (legal release not aliased)

- **First observed:** 2026-12-27 ~14:23Z, merge commit `3c60807` (PR #91 — Terms/Privacy + consent).
- **Evidence:** GitHub commit status `Vercel: pending — Waiting for checks to complete`
  unchanged for >1h after all required checks completed (CI success on main).
  `https://aegisreview-ai.vercel.app/terms` → 404 (fetch_page); `/app` served
  the pre-legal build. `GET /api/health` stayed 200 from the previous
  deployment. The identical code passed the PR's Vercel *preview* deploy and
  full CI, so this was a production-pipeline stall, not a build problem.
- **Agent-side diagnosis limit:** the Vercel connector token cannot read
  deployments (`Access denied` on `list_deployments`; PR-012 scope loss), so
  the stuck build's logs were not inspectable from the session.
- **Resolution (same day):** the next commit to `main` (PR #92) re-triggered
  the production build and cleared the queue. Verified from the public
  domain: `GET /terms` now serves the versioned legal page and `/app` serves
  the consent build.
- **Status: RESOLVED — production verification passed for the legal release.**

## PF-8 · OPEN · Vercel production deploy pending for `ddd4df4` (PR #95, engineering release)

- **Observed:** 2026-12-27, merge of PR #95 (32 engineering improvements).
- **Evidence:** commit status `Vercel: pending` >20 minutes after merge (same
  stall pattern as PF-7); site remains UP on the previous production build
  (verified: `GET /terms` serves the versioned legal page; no downtime).
  CI on the PR head passed all 11 checks (Unit & API, Lint, Docker, jsdom,
  real-Redis worker, preview deploy of identical code).
- **Known pattern:** PF-7 resolved itself when the next main commit
  re-triggered the build queue; expect the same here, or owner hits
  **Redeploy** in the Vercel dashboard.
- **Post-deploy verification to run:** `/static/img/logo-full.webp` → 200
  (~48 KB); `/app` HTML contains `image/webp` picture sources;
  `GET /api/admin/metrics` exists (admin token); register → stored hash
  `$argon2id$`; `X-Total-Count` on `GET /api/scans`.
- **Status: OPEN — monitoring; no user impact (previous build still serving).**
