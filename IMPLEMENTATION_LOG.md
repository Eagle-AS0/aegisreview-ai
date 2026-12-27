# Implementation Log

Chronological record of engineering iterations. Findings/evidence detail:
`PROJECT_AUDIT.md`. Test evidence: `TEST_REPORT.md`.

## 2026-12-27 — Engineering recovery: production auth incident

Live `/api/health` showed production on ephemeral SQLite fallback
(`database_fallback: true`): Vercel `DATABASE_URL` pointed at a stale
Supabase project (`koidvejsmviqocbkclgr`) with a dead password — the root
cause behind "admin login breaks / data vanishes / forgot password dead".
Fixes shipped: Public-origin derivation for reset/verify mail (forgot
worked end-to-end over real SMTP locally), `require_real_db()` 503 guard
on auth writes during fallback, `/tmp` secret-key fallback, health
`config_warnings` + DSN-host scrubbing, SPA `super_admin` lockout fix
(ROLE_HOME/ROLE_NAV/guards + jsdom regression harness in CI), Supabase
Auth site-url/allowlist correction. Production env fixes (DATABASE_URL,
SECRET_KEY, SMTP_*, GOOGLE_*) remain owner actions — see
`PRODUCTION_FAILURES.md`. Evidence: 25/25 real-HTTP auth matrix, 16/16
product checks, **522 pytest**, jsdom 23/23 + 47/47 + superadmin 7/7.
Full audit set: `FULL_PROJECT_AUDIT.md` + 6 companions.

## 2026-12-27 — Developer Approval & Permission Management

Implemented the full approval workflow on the existing RBAC (no parallel
role system): registration/onboarding create a plain USER + `pending`
application (optional `requested_permissions`, validated against the
10-permission developer catalog); Super Admin-only endpoints for list,
summary counts, detail+history, approve (assign selected permissions or
role defaults), reject/info-required (reason shown to applicant), suspend,
reactivate, granular permission updates, and full revoke (role → USER,
re-appliable). New tables `user_permissions` (grant/revoke overrides,
unique per user+permission) and `developer_approval_events` (audit trail);
`effective_permissions()` + db-aware `has_permission` enforce the live set
server-side (suspended ⇒ USER set; verdicts require `reviews.perform`;
suspended developers excluded from assignment). Every transition writes
an event, a system log, and a notification to the applicant. Frontend:
SPA + `/admin` Developer Management tabs, registration/onboarding/
settings permission picker, dashboard/developer-workspace status states.
Production migration `20261227085423_aegis_developer_permissions_review`
applied (RLS on, deny-by-default). Tests: `tests/test_developer_approvals.py`
(15) + migration regression; suite **519 passed**, jsdom 23/23 + 47/47,
ruff clean. Detail: `docs/ARCHITECTURE.md` § Developer approval.

## 2026-12-27 — Emergency: Vercel `buildCommand` 256-char schema failure

**Symptoms:** deployments of `7985084` and merge `18027aa`
(branch `arena/38483fe4-aegisreview-ai`) rejected:
`vercel.json schema validation failed: buildCommand should NOT be longer
than 256 characters`.

**Root cause (verified via GitHub API contents at each ref):** both parents
of `18027aa` (`7985084`, `dd9df7f`) already contained a **497-char**
`buildCommand` — the copy chain plus an inline cache-busting `sed` loop
(`for f in public/*.html; do ... sed ?v=$SHA ...`). `7985084` itself didn't
touch `vercel.json` (workflows/docs only), so its deployment failed on the
inherited file; the merge `18027aa` inherited it again. No generator
script or workflow writes `vercel.json` (grepped `scripts/`, `.github/`,
`aegis/`); there is exactly one `vercel.json` (repo root), no
`package.json`/lockfiles (Python project), no `vercel.toml/.ts`.

**Why the previous repair didn't resolve it:** the fix was implemented and
verified in a *different* Arena branch's working tree
(`arena/f62f434b-aegisreview-ai`) but never committed/pushed, so the
failing branch's deployments were byte-identical. Lesson recorded:
**verify the committed file, and land fixes on the branch that deploys.**

**Fix:**
- Moved the entire build (stage `aegis/static` → `public/`, copy the three
  shells, stamp `?v=${VERCEL_GIT_COMMIT_SHA}` onto `/static` asset URLs in
  the staged HTML) into `scripts/vercel_build.sh` — byte-for-byte the
  18027aa logic, `if [ -f ]`-guarded.
- `vercel.json`: `"buildCommand": "bash scripts/vercel_build.sh"`
  (28 chars) — all other config preserved (framework/install/output pins,
  `regions`, `functions`, headers). Header alignment with the 18027aa
  smoke expectations: `X-Frame-Options: SAMEORIGIN` + `Strict-Transport-
  Security` added in both `vercel.json` and the API middleware.
- `.vercelignore`: removed `scripts` exclusion (the build script must
  ship), kept `scripts/loadtest|perf` excluded.
- `scripts/prod_smoke.py`: ported the 1b headers-and-busting step.
- Regression tests: `len(buildCommand) <= 256`, script staging+stamping
  (incl. idempotent re-run), vercelignore must not exclude `scripts/`.

**Verification:** production build executed (`BUILD_OK`, 11 stamped refs in
`public/app.html`); full backend suite 497 passed; jsdom harnesses passed
(app E2E 23, onboarding 47, UI-23, console clean); live local server checks
(headers, routes, ZIP-slip, CI gate). Committed as `28f6d0d` on
`arena/f62f434b-aegisreview-ai` and pushed; **PR #74** opened to `main`.
The Vercel GitHub check on PR #74 concluded **SUCCESS** (preview
deployment built and READY) — the first green deployment since the
497-char command landed. Preview content itself is behind the project's
SSO protection (`all_except_custom_domains`), so it was verified by the
deployment check, not by fetching the preview body. Remaining: merge PR
#74, then confirm the production deployment + `prod_smoke.py` headers/
busting step on the public domain (see `ENGINEERING_BACKLOG.md` P0).

## 2026-12-27 — Supabase Preview failure on main root-caused; main merged into this branch

The reported failure was the **Supabase Preview check on `main`** (tip
`ac1d3a0`, merge of PR #75; check-run 161029943786, failure in 5s), not
PR #74 (its Supabase Preview checks were `skipped`). Root cause: the two
corrective migrations applied directly to the production DB on
2026-12-27 — `20261227080227` (storage policies) and `20261227080558`
(RLS) — existed in the remote migration history but **not** in `main`'s
`supabase/migrations/` (12 files vs 14 remote versions), so the
persistent-branch sync validation failed with "Remote migration
versions not found in local migrations directory."

`origin/main` (PRs #68–#75, incl. the parallel deployment-recovery work:
runtime cache-busting, `scripts/build_static.sh`, tracker/results
updates, repair-workflow freshness gate) was merged into this branch
and reconciled: production-proven `_cache_busted`/`_asset_version`
runtime stamping kept; this branch's superset `vercel.json` +
`scripts/vercel_build.sh` (28-char buildCommand) kept as the build
path, with `build_static.sh` retained as an unused alternate; the
duplicate subset `security_headers` middleware from main dropped (the
observability middleware already sets a superset incl. HSTS 63072000);
repair-domain kept main's freshness logic with secrets-only credentials
(auto-merged); tracker/results/test_api taken from main. Migrations
parity on this branch is exact (14 files = 14 remote versions), so
merging PR #74 to `main` restores parity there — the main-tip Supabase
Preview check is the acceptance test after merge.

## 2026-12-27 — RLS enabled on all public tables (advisor lint 0013 investigated)

A Supabase Security Advisor finding reported `public.projects` public
with RLS not enabled, and the request was to put all tables under RLS.
Live inspection of the only accessible Supabase project
(`ikmopfgsmifnsycpbtfe`; REST schemas `public,graphql_public`) showed
all 29 public tables already `relrowsecurity=true` (migration
`20261225135309`, hardcoded list) and zero SELECT/INSERT/UPDATE/DELETE
grants for `anon`/`authenticated`. Lint 0013 fires only when RLS is off
**and** a REST role holds SELECT, so the finding cannot describe this
database (stale advisor cache or a different database/branch DB; the
connector exposes exactly one project and one `main` branch).

Applied regardless, as production migration `20261227080558`
(`aegis_rls_enable_all_public_tables`): a dynamic `pg_class` loop
ENABLEs RLS on every current public table (ordinary + partitioned — no
hardcoded list to drift), REVOKE ALL removes every remaining
anon/authenticated table privilege (residual
REFERENCES/TRIGGER/TRUNCATE on 25 tables), and ALTER DEFAULT PRIVILEGES
stops future postgres-created tables inheriting REST grants. Verified
live: 0 public tables without RLS, 0 REST-role grants, db/rest/auth
`ACTIVE_HEALTHY`. Deliberately no FORCE ROW LEVEL SECURITY and no new
policies — the backend connects as `postgres` (`rolbypassrls=true`) and
is the authorization layer; REST roles stay deny-by-default (the
advisor's `rls_enabled_no_policy` INFO is expected by design).

App-side durability: `aegis/db.py` gained
`_enable_rls_on_public_tables()`, called from `init_db()` — on
PostgreSQL it enables RLS on any public table missing it (tables
created by `create_all` on a fresh database included) at a steady-state
cost of one catalog query; SQLite is a no-op. Regression tests pin the
migration's dynamic coverage/revokes and the startup wiring (targeted
suites: 49 passed; ruff clean). Same SQL committed as
`supabase/migrations/20261227080558_aegis_rls_enable_all_public_tables.sql`.

## 2026-12-27 — Supabase Storage integration: broken owner policies fixed in production

The Vercel dashboard's Supabase Storage guide link prompted a live
re-inspection of `storage.buckets`/`pg_policies` (the guide page itself is
login-walled; the connector is the evidence source). Buckets matched the
migration exactly (4 private buckets, limits/MIME types) — but all four
owner policies were broken: `qual` read
`bucket_id = 'aegis_<bucket>_owner'` (the policy *name*). Root cause: the
original migration's `format('... bucket_id = ''%1$s'' ...',
'aegis_'||bucket||'_owner')` — `%1$s` is format()'s first argument. The
policies were fail-closed (authenticated access matched nothing; 0 objects
existed; service-role bypass unaffected), and the earlier audit probe had
checked only the `foldername` fragment, not `bucket_id`.

Fix applied to production as Supabase migration `20261227080227`
(`aegis_storage_policy_fix`): drop + recreate all four policies with the
bucket as a `%L` literal (one format argument per placeholder — an
attempted one-arg version failed with Postgres 22023 and was corrected
before applying). Re-verified in `pg_policies`: `bucket_id = '<bucket>'`
×4, `authenticated` only, zero `anon` policies. The same SQL is committed
as `supabase/migrations/20261227080227_aegis_storage_policy_fix.sql`
(original applied migration left untouched), with a regression test in
`tests/test_security_hardening.py`. Note the app still persists no blobs
by design (`docs/database/STORAGE_ARCHITECTURE.md` §1) — this makes the
provisioned buckets actually usable for the §4 adoption path.

## 2026-12-27 — Iteration 2: Vercel project configuration

Pinned `framework: fastapi`, `installCommand`, `outputDirectory` in
`vercel.json` (override dashboard drift); split static cache rules
(JS/CSS `must-revalidate`, images long-cache; PR-005); added
`.vercelignore` and `.github/dependabot.yml`. Detail: `PROJECT_AUDIT.md` #15–18.

## 2026-12-27 — Iteration 1: security hardening audit

Bounded ZIP extraction + capped uploads + shared extractor, CI-gate and
snippet rate limits, Redis fixed-window TTL fix, login timing parity +
failure clearing, security headers, same-origin CORS default, workflow
secrets-via-inputs removal, `pyproject.toml` sync, duplicate OpenAPI
operationId fix. Detail: `PROJECT_AUDIT.md` #1–14. Suite then: 493 passed.
