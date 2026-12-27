# FULL PROJECT AUDIT — final recovery mandate (2026-12-27)

Master audit. Detailed registers: PRODUCTION_FAILURES.md (live incidents),
DATABASE_AUDIT.md, AUTHENTICATION_AUDIT.md, BACKEND_AUDIT.md, UI_UX_AUDIT.md,
APPLICATION_ROUTE_INVENTORY.md. Statuses: IMPLEMENTED / LOCALLY VERIFIED /
INTEGRATION VERIFIED / PRODUCTION VERIFIED / BLOCKED.

## Verdict table (every major claim about the app, with evidence)

| Area | Status | Evidence |
|------|--------|----------|
| Codebase integrity | PRODUCTION VERIFIED | 519 tests pass (166 s), ruff clean; CI green on main through #87 |
| Scanning engine (53 rules, 2.0.0) | PRODUCTION VERIFIED | prod smoke: snippet 200 findings=2, ZIP 200 files=2, findings 200 rows=10 |
| ZIP upload safety (caps/slip/nested) | PRODUCTION VERIFIED | unit suite + prod smoke zip step |
| PDF report generation | PRODUCTION VERIFIED | prod smoke pdf_report: 200, 4257 bytes, %PDF magic (run 52080128381) |
| Project/scan history | PRODUCTION VERIFIED | prod smoke project_history: 200 rows=6 |
| First-party auth (email) | PRODUCTION VERIFIED (until PF-1) | smoke login/duplicate-409 across 3 runs 12-26→12-27 |
| RBAC (5 roles, server-side) | PRODUCTION VERIFIED (until PF-1) | 44 RBAC tests + smoke profile role=user |
| Google Sign-In | INTEGRATION VERIFIED | 37 OAuth tests; live preview with real client ID (google:true); prod BLOCKED (PF-3) |
| Forgot password | INTEGRATION VERIFIED | full E2E proof locally (email→token→reset→login); prod BLOCKED (PF-4) |
| Security headers + cache busting | INTEGRATION VERIFIED (prod blocked by PF-2) | unit tests; fresh-build marker pending alias |
| Deployment pipeline | PARTIALLY BLOCKED | builds succeed since #73; domain alias gated by PF-2 |
| **Production data plane** | **BLOCKED (PF-1)** | health fallback=true, password rejected — owner DATABASE_URL fix required |
| Supabase dashboard project (ikmopfgr…) | NOT IN USE (staging) | connector-verified: users=3, app tables 0 rows; prod uses koidvejsmviqocbkclgr (owner-confirmed) |
| RLS | IMPLEMENTED + strengthened | 29/29 tables enabled; PR #74 added revoke-REST-grants pass (parallel session) |
| Admin login | BLOCKED **only** by PF-1 | fallback DB has no real accounts; code path verified by smoke history |

## Known duplicate/redundant artifacts (inspected, cleaned)

- `scripts/build_static.sh` (mine) vs `scripts/vercel_build.sh` (parallel
  session PR #74) → duplicate removed, canonical = vercel_build.sh.
- Docs overlap (recovery tracker vs PRODUCTION_FAILURES) →
  PRODUCTION_FAILURES scoped to *live incidents only*.

---

## Addendum — PR #81 recovery audit detail (2026-12-27)

Detailed findings from the parallel recovery session, merged into this canonical document to avoid divergent duplicates (root-level copies removed).

Evidence-based audit produced during the engineering-recovery iteration.
Companion files: `APPLICATION_ROUTE_INVENTORY.md`, `DATABASE_AUDIT.md`,
`AUTHENTICATION_AUDIT.md`, `BACKEND_AUDIT.md`, `UI_UX_AUDIT.md`,
`PRODUCTION_FAILURES.md`, `PRODUCTION_READINESS.md`.

## 1. What the system actually is

| Layer | Implementation |
|---|---|
| Frontend | Vanilla-JS SPA (`aegis/static/js/app.js`, `api.js`, `ui.js`) served same-origin; standalone consoles `/admin` (`admin.html`) and `/superadmin` (`superadmin.html`); marketing/docs pages in `aegis/pages/` |
| Backend | FastAPI monolith `aegis/api/app.py` (~4,600 lines) + routers `oauth.py`, `auth_email.py`; 136 `/api` routes |
| Auth | App-issued JWTs (HS256, `SECRET_KEY`) against `public.users` (bcrypt). **Supabase Auth (GoTrue) is not used** — `auth.users` is empty (verified 2026-12-27). OAuth via Google GIS + authorization-code/PKCE flows implemented server-side |
| Database | Supabase Postgres (`ikmopfgsmifnsycpbtfe`, eu-west-1): 31 public tables, RLS on all, 51 FKs, 119 indexes. SQLAlchemy models in `aegis/db.py`; migrations in `supabase/migrations/` (15 files, remote-parity verified) |
| Scanner | Deterministic engine `aegis/engine/` (53 rules, 12 languages) |
| AI | BYOK: per-user encrypted keys (`aegis/byok.py`, `providers.py`); static analysis works without any key |
| Hosting | Vercel (`vercel.json`, `scripts/vercel_build.sh`), `api/index.py` entrypoint |
| Jobs | Optional Redis queue; inline fallback on serverless |

## 2. Headline finding (production incident)

**Production was not running on the project database at all.** Live
`GET /api/health` on 2026-12-27 reported `database_engine: sqlite` with
`database_fallback: true` — the Vercel `DATABASE_URL` points at a different
Supabase project (`koidvejsmviqocbkclgr`, us-east-1) whose password no
longer authenticates, so the app silently fell back to an ephemeral SQLite
file. Every cold start wiped user data; no admin existed in that database;
password-reset mail could not work. This single misconfiguration explains
"admin login breaks", "forgot password not working", and data appearing to
vanish. Detail: `PRODUCTION_FAILURES.md` **PF-01**.

## 3. Findings register

| # | Location | Root cause | User impact | Solution | Status | Evidence |
|---|---|---|---|---|---|---|
| F-01 | Vercel env `DATABASE_URL` | Points to stale project `koidvejsmviqocbkclgr` with rotated/wrong password; probe fails → SQLite fallback | Admin login fails; all data ephemeral; resets broken | Set `DATABASE_URL` to the `ikmopfgsmifnsycpbtfe` pooler DSN in Vercel (Production + Preview), redeploy | **BLOCKED (user config)** | Live `/api/health` fallback reason; `DATABASE_AUDIT.md` §2 |
| F-02 | `aegis/security.py` (`secret_key` via `config.py`) | `SECRET_KEY` unset in prod → generated key file write fails on serverless FS → per-instance ephemeral key | Sessions/resets intermittently invalid across instances ("random logouts") | `/tmp` fallback added; **set `SECRET_KEY` env** (documented) | Code: IMPLEMENTED · env: BLOCKED | Code + health `secret_key_unset` warning |
| F-03 | `aegis/api/auth_email.py` `email_ready()` | Required `PUBLIC_ORIGIN`; unset in prod → forgot-password answered "not configured" and sent nothing even with SMTP set | Password recovery impossible | Origin derived per-request (env → Vercel prod URL → request host); readiness = SMTP configured | IMPLEMENTED + INTEGRATION VERIFIED (local) | Real-HTTP repro 25/25 incl. SMTP-sink capture; `tests/test_auth_recovery.py` |
| F-04 | `aegis/static/js/app.js` (`ROLE_HOME`, `ROLE_NAV`, `renderAdmin` guard) | No `super_admin` entries; SPA guard accepted only `admin` | Super Admin logged in but was bounced to the user dashboard / "Admin privileges required" — read as broken admin login | `super_admin` home/nav/guard fixes | IMPLEMENTED + INTEGRATION VERIFIED (jsdom) | `tests/ui/assert_superadmin_spa.js` 7/7; added to CI |
| F-05 | Auth endpoints generally | On DB-fallback the app happily wrote accounts/tokens into ephemeral SQLite and reported success | Phantom accounts, lost resets, fake-working auth | `require_real_db()` → 503 on register/login/forgot/reset/verify/GIS/exchange/oauth-start when fallback active | IMPLEMENTED + tested | `tests/test_auth_recovery.py::test_db_fallback_guard_blocks_auth_writes` |
| F-06 | `/api/health` | `database_fallback_reason` leaked DB host/project ref publicly | Information disclosure | Host scrubbed in public reason; added `config_warnings` codes (`database_fallback`, `secret_key_unset`, `smtp_unconfigured`, `public_origin_unset`) | IMPLEMENTED + tested | `test_health_flags_fallback_and_scrubs_db_host` |
| F-07 | Supabase Auth config (`ikmopfgsmifnsycpbtfe`) | `site_url=http://localhost:3000`, empty redirect allowlist, Google provider disabled | Any future Supabase-hosted OAuth redirect would fail in prod | `site_url` + allowlist corrected via connector (`2026-12-27`) | IMPLEMENTED (verified in response) | `DATABASE_AUDIT.md` §4 |
| F-08 | Google sign-in config | `GOOGLE_CLIENT_ID/SECRET` not set in Vercel; Google console origins unknown from here | Google button hidden; users conclude "Google auth not implemented" | Code paths complete (GIS + code flow); set env vars + Authorized JavaScript origins `https://aegisreview-ai.vercel.app`, redirect URI `…/api/auth/oauth/google/callback` | Code: IMPLEMENTED + LOCALLY VERIFIED · config: **BLOCKED (user)** | `AUTHENTICATION_AUDIT.md` §3; unit tests 31 in `tests/test_oauth.py` |
| F-09 | SMTP (app-side mail) | `SMTP_HOST/FROM` unset in prod → reset/verify mail impossible | Forgot-password dead even after F-03 | Configure app SMTP (e.g. Resend/SendGrid/Gmail) env vars; documented in `docs/11-auth-setup.md` | **BLOCKED (user config)** | Health `smtp_unconfigured` warning surfaces it |
| F-10 | Developer approvals (previous iteration, PR #81) | — | — | Complete workflow shipped (see `docs/ARCHITECTURE.md`) | IMPLEMENTED + INTEGRATION VERIFIED | 15 tests + jsdom SPA harness |

## 4. What is genuinely implemented (verified, not assumed)

- Email/password auth lifecycle (register → login → refresh → logout-all
  w/ session epochs), throttled + timing-uniform login. **Real-HTTP matrix
  25/25** against a booted server (`/tmp/repro_auth.py` during recovery).
- Google OAuth **both** flows: GIS one-tap (JWKS RS256 + audience + nonce)
  and authorization-code + PKCE, with safe identity linking (verified-email
  only). 31 unit tests; garbage-credential rejection verified live.
- Password reset: SMTP delivery, hashed single-use tokens (30 min),
  session invalidation on reset. Captured-mail end-to-end locally.
- Roles/permissions: single server-side model (`ROLE_PERMISSIONS` +
  `user_permissions` overrides + suspension), DB-read on every request.
- Core product: project CRUD → snippet/ZIP scans with real findings
  (severity/file/line) → PDF reports (real bytes + history) → cross-user
  isolation. **16/16 real-HTTP checks.**
- DB: 31 tables, RLS everywhere, FK/unique/index inventory in `DATABASE_AUDIT.md`.

## 5. Test evidence (2026-12-27, this iteration)

- Full pytest: **522 passed** (519 + 3 new recovery regressions)
- Auth-focused: `test_auth_flows.py` + `test_oauth.py` + `test_auth_recovery.py` = **54 passed**
- jsdom: app E2E **23/23**, onboarding **47/47**, ui23 ✅, console ✅,
  superadmin SPA **7/7** (new)
- Ruff clean; `node --check` clean on all shipped JS

## 6. Explicit non-goals / decisions

- **No migration to Supabase Auth (GoTrue) in this iteration.** The app's
  identity store is `public.users` + its own JWTs; `auth.users` is empty.
  Replacing it would be a separate, risky identity migration (passwords,
  sessions, onboarding, approvals all hang off it). Google sign-in is
  implemented against Google directly (GIS + code flow), which is the
  user-visible requirement. Supabase Auth config was still corrected
  (site_url/allowlist) so a future GoTrue adoption isn't blocked by config.
- No production data was deleted or recreated; no new Super Admin was
  manufactured to mask the env problem (the 3 existing Super Admins in
  `ikmopfgsmifnsycpbtfe` are intact, active, verified).
