# Project Audit — AegisReview AI

Living engineering record (audit + backlog + test report + known limitations
in one file to avoid duplicating `docs/`). Updated per iteration.

- **Baseline audited:** `main` @ `33c3139` (branch `arena/f62f434b-aegisreview-ai`)
- **Live:** https://aegisreview-ai.vercel.app/ — `GET /api/health` verified
  2026-12-27: `status ok`, v2.6.0, PostgreSQL via Supabase pooler,
  `database_fallback=false`, `schema_probe=ok`, Redis disabled (inline mode).
- **Supabase (read-only connector inspection):** project `ACTIVE_HEALTHY`
  (db/rest/auth healthy); 29 public tables, **RLS enabled on all 29**; only
  four permissive policies exist (all `SELECT`: `users` own-row by Supabase
  JWT email + admin-gated `users`/`platform_settings`/`role_permissions` via
  `aegis_is_admin()`) — deny-by-default otherwise. Applied migrations match
  `supabase/migrations/` exactly (12 files, same versions/names).
- **Vercel connector:** token lacks project-list scope (`Access denied`) —
  deployment/env configuration was **not** verified through the dashboard
  API this iteration; only the public health endpoint above. Not claimed.

## Iteration 1 — fixed (highest value first)

| # | Sev | Finding | Files | Fix |
|---|-----|---------|-------|-----|
| 1 | Critical | `POST /api/ci/gate` was unauthenticated **and unbounded**: whole upload buffered in memory, ZIP extracted with no file-count/per-file/total caps (zip-bomb → scratch-fill/CPU DoS), corrupt ZIPs produced 500s. Docs also wrongly claimed it required auth. | `aegis/api/app.py`, `docs/05-api-reference.md` | Per-IP hourly budget (60/h), chunked capped read (413 early), shared bounded extractor, corrupt/encrypted ZIP → 400. Endpoint stays stateless/unauthenticated by design; doc corrected. |
| 2 | High | All three ZIP paths (inline upload, background jobs, CI gate) duplicated extraction logic with a `str.startswith` zip-slip check (admits sibling-prefix paths like `<dest>_evil/…`), no total-decompressed cap, and header-claimed sizes trusted. Background-job path had **no file-count cap at all**. | `aegis/api/app.py`, `aegis/config.py` (`MAX_ZIP_EXTRACTED_MB`) | One `_extract_zip_safely` helper: `is_relative_to` containment, `MAX_ZIP_FILES`, per-file and total caps enforced on bytes actually written, symlink entries skipped, streaming copy. |
| 3 | High | Upload size check ran **after** `await file.read()` — a client could force unbounded spooling before the 413. | `aegis/api/app.py` | `_read_upload_capped` reads in 1 MiB chunks and aborts past the limit. |
| 4 | High | Redis rate limiter re-armed `EXPIRE` on **every** hit → fixed windows silently became sliding windows (hourly caps never reset under steady use). Affected login, AI, repo, v1, CI budgets. | `aegis/ratelimit.py` | Expire only when a window opens (`count == 1`); added `clear()`. |
| 5 | High | Login: (a) failures were never cleared on success (`_clear_login_failures` was a no-op `pass`), so 9 fails + success + 1 fail locked the user out; (b) unknown-user logins skipped bcrypt entirely → timing oracle for email enumeration despite identical 401 text. | `aegis/api/app.py` | Success clears the counter; unknown/OAuth-marker accounts verify against a dummy bcrypt hash for timing parity. |
| 6 | High | `POST /api/scans/snippet` — free compute, usable anonymously — had **no rate limit** (unlike repo/AI/v1 endpoints). | `aegis/api/app.py` | 120/h per IP anonymous, 300/h per signed-in user. |
| 7 | Medium | No browser security headers anywhere (FastAPI or Vercel). For a security product this is the first thing an auditor checks. | `aegis/api/app.py`, `vercel.json` | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, CSP `frame-ancestors/object-src/base-uri/form-action` on API responses and on the Vercel CDN shell; `Cache-Control: no-store` on `/api/auth/*`. |
| 8 | Medium | `CORS_ORIGINS` defaulted to `*` — unnecessary risk for a same-origin SPA with bearer tokens. | `aegis/config.py`, `.env.example`, `docs/07-deployment.md`, `docs/ENVIRONMENT_VARIABLES.md` | Default is now empty (same-origin only); split-origin deployments set exact origins. `"*"` honoured only when set deliberately. |
| 9 | Medium | GitHub workflows accepted credentials as `workflow_dispatch` **inputs** (`vercel_token`, `super_admin_password`, Google secret) — inputs are persisted in run metadata visible to anyone with Actions read access. `commit_to_branch` was also interpolated directly into shell scripts. | `.github/workflows/{diagnose-vercel,repair-domain,fix-vercel-deployment,capture-screenshots,loadtest,prod-smoke}.yml` | Credentials come only from repository secrets (inputs removed); branch passed via step `env:` instead of shell interpolation. **Operator action: ensure `VERCEL_TOKEN` (and bootstrap secrets) exist as repo secrets before dispatching.** |
| 10 | Medium | ZIP guard “skipped/blocked” notes were appended to an in-memory result, then dropped by the DB round-trip — users never saw them. | `aegis/api/app.py` | Surfaced as `meta.skipped_files` on the immediate upload response. |
| 11 | Low | Duplicate OpenAPI `operationId` (`oauth_callback` GET+POST) — schema warning on every docs load. | `aegis/api/oauth.py` | Per-method `operation_id`s. |
| 12 | Low | `pyproject.toml` lied: “pins mirror requirements.txt” but lacked `httpx`/`redis`; version `2.0.0` vs app `2.6.0`; Homepage pointed at a different repo (`Panelv4/…`); wheel excluded `aegis/pages/**` (pip-installed app 404s public pages). | `pyproject.toml` | Synced pins/version/URLs; added `pages/**/*` to package-data. Verified by building a wheel: pages included, metadata correct. |
| 13 | Low | Avatar `<img src>` interpolated unescaped in `app.js` (server regex makes breakout unlikely today; defense-in-depth). | `aegis/static/js/app.js` | `UI.esc(...)` on all three avatar sinks. |
| 14 | Low | `.env.example` omitted most variables (CORS, BYOK key, SMTP, OAuth, limits, git token) — fresh deploys guess. | `.env.example` | Completed template, values-free. |

## Test report (Iteration 1)

- Environment: Python 3.11 venv from `requirements-dev.txt` (sandbox has no
  system pytest; network limited to PyPI/GitHub).
- Baseline before changes: **479 passed**.
- Added `tests/test_security_hardening.py` (14 tests): extractor containment
  incl. sibling-prefix, count cap, symlink skip, corrupt-ZIP 400, blocked-path
  surfacing, CI-gate IP budget, Redis TTL non-extension (fakeredis), login
  counter clearing (9 fails → success → 9 fails → success), dummy-hash login
  path, security headers, auth `no-store`, CORS defaults, unique OpenAPI ids.
- After changes: **493 passed**, 1 warning (upstream Starlette/TestClient
  deprecation; the duplicate-`operationId` warning is gone).
- `ruff check aegis tests api` clean; `node --check` clean on edited JS;
  all workflow YAML parses; `vercel.json` parses; wheel build verified.
- **Not run:** jsdom/Playwright UI harnesses and Docker/Terraform/K8s CI jobs
  (no Chrome/browser or Docker in this sandbox) — they remain CI-only.
  Production behaviour of this change-set is unverified until merged/deployed.

## Addendum — Supabase Preview failure on `main` (migration parity)

The Supabase Preview failure was on the `main` tip (`ac1d3a0`, PR #75
merge), not on PR #74: production's migration history held
`20261227080227` + `20261227080558` while `main`'s
`supabase/migrations/` lacked both files (12 vs 14), failing
persistent-branch validation. `origin/main` was merged into the PR #74
branch with conflicts reconciled (runtime cache-busting and tracker/
results/tests from main kept; superset `vercel.json` + build script,
security hardening, and both migration files from this branch kept;
duplicate subset headers middleware dropped). Parity is exact on the
branch (14 = 14); merging PR #74 puts the files on `main`, after which
the main-tip Supabase Preview check must go green — verified
post-merge (see final report to owner; cannot be committed from this
branch after its PR merges).

## Addendum — Advisor lint 0013 (`public.projects` RLS) investigated

A Supabase Security Advisor finding claimed `public.projects` had RLS
disabled. Live `pg_class` inspection of the only accessible project
(`ikmopfgsmifnsycpbtfe`) showed all 29 public tables already
`relrowsecurity=true` (migration `20261225135309`) and zero
SELECT/INSERT/UPDATE/DELETE grants for `anon`/`authenticated` — lint
0013 requires both conditions, so the finding was stale (advisor cache)
or from another database. Applied dynamic migration `20261227080558`
anyway (ENABLE RLS on every public table via `pg_class` loop, REVOKE ALL
from REST roles incl. residual REFERENCES/TRIGGER/TRUNCATE, default-
privileges revoke) and verified 0 tables without RLS / 0 REST grants /
healthy db+rest+auth. Added startup enforcement
(`_enable_rls_on_public_tables` in `init_db`, PostgreSQL-only, one
catalog query steady-state) so tables created by `create_all` on fresh
databases are covered too. FORCE left off deliberately: the backend
connects as `postgres` (BYPASSRLS) and is the authorization layer; the
residual `rls_enabled_no_policy` INFO is expected by design.

## Addendum — Supabase Storage owner policies were broken in production (fixed)

Live `pg_policies` inspection (prompted by the Vercel↔Supabase Storage
integration link; the guide page itself is login-walled) showed all four
`aegis_*_owner` storage policies predicated on
`bucket_id = 'aegis_<bucket>_owner'` — the policy name, from the original
migration's `format(... '%1$s' ..., 'aegis_'||bucket||'_owner')`. Buckets
themselves matched spec (4 private, limits/MIME correct); storage held 0
objects; anon had (and has) no policies. Fixed in production via Supabase
migration `20261227080227` (bucket passed as `%L`, one arg per placeholder)
and re-verified: all four predicates now `bucket_id = '<bucket>'` with the
owner-folder clause intact. Same SQL committed as
`supabase/migrations/20261227080227_aegis_storage_policy_fix.sql` +
regression test. The earlier docs claim “policies verified” was wrong —
the probe never printed the `bucket_id` predicate; corrected in
`docs/database/STORAGE_ARCHITECTURE.md` and `DATABASE_TEST_REPORT.md`.

## Emergency iteration — Vercel buildCommand 256-char schema failure

**Root cause (verified, not assumed):** commits `7985084` and merge
`18027aa` on `arena/38483fe4-aegisreview-ai` contain a **497-char**
`vercel.json` `buildCommand` (copy chain + inline cache-busting `sed`
loop), exceeding Vercel's 256-char schema limit — deployments were
rejected at validation, before any build. Both parents of the merge
already had the long command; `7985084` didn't touch `vercel.json`.
No workflow/script regenerates `vercel.json` (grepped); exactly one
config file exists (repo root); no `package.json`/lockfiles (Python).

**Why the first repair didn't land:** it was verified in this branch's
working tree but never committed, so the deploying branch was unchanged.

**Permanent fix:** logic extracted to `scripts/vercel_build.sh`
(preserves the 18027aa staging + `?v=<sha>` stamping exactly);
`buildCommand` is now `bash scripts/vercel_build.sh` (**28 chars**).
Headers aligned to the 18027aa smoke contract (`SAMEORIGIN` + HSTS in
`vercel.json` and API middleware; `scripts/prod_smoke.py` step 1b
ported). `.vercelignore` no longer excludes `scripts/`. Regression
tests pin `len(buildCommand) <= 256` and the script's behavior.
**Deployment verified at preview level:** committed `28f6d0d`, pushed,
PR #74 to `main` — Vercel GitHub check concluded SUCCESS (preview built
READY; body behind `all_except_custom_domains` SSO). Production deploy +
prod-smoke confirmation remain after merge (`ENGINEERING_BACKLOG.md` P0).
CLI/connector dashboard reads remain blocked in-sandbox.

## Iteration 2 — Vercel project configuration (docs: project-configuration)

Audited `vercel.json` against <https://vercel.com/docs/project-configuration>
and its `vercel-json` reference. The existing shape was largely correct
(`regions`, `functions.maxDuration`/`includeFiles`, wildcard `headers` all
match the documented forms; **no `rewrites`** — a past experiment broke
`/app`/`/admin` and is regression-guarded in `tests/test_admin_route.py`).
Dashboard-side settings could **not** be re-verified: the Vercel connector
token is denied project reads (`Access denied` on get/list project and
deployments; owner must widen its scope) — so repo-pinned configuration is
the reliable lever:

| # | Sev | Finding | Files | Fix |
|---|-----|---------|-------|-----|
| 15 | Medium | Framework preset/install/output lived only in dashboard settings (docs/07 said “preset: fastapi”) — the drift class behind the stale-domain incident (PR-001). | `vercel.json` | Pinned `"framework": "fastapi"`, `"installCommand": "pip install -r requirements.txt"`, `"outputDirectory": "public"` in-repo; per docs these override Project Settings. |
| 16 | Medium | Blanket `/static/*` cache `max-age=3600` + SWR 24 h with **unhashed** JS/CSS filenames (no `?v=` in HTML) served stale bundles post-deploy (PR-005, previously “accepted”). | `vercel.json`, `docs/07-deployment.md`, `docs/PRODUCTION_RECOVERY_TRACKER.md` | JS/CSS → `max-age=0, must-revalidate`; images keep 3600+SWR. Deploy-time `curl -I /static/js/app.js` verification still pending. |
| 17 | Low | No `.vercelignore`: CLI deploys upload screenshots/tests/docs/etc.; and a future `.vercelignore` created naively would silently stop `.gitignore` secret exclusions applying to uploads. | `.vercelignore` | Added with secrets re-listed (`.env*`, `*.db`, `.aegis_secret`, tfstate) and generated `public/` + non-runtime trees excluded; runtime inputs (`aegis/`, `api/`, `samples/`, requirements) untouched. |
| 18 | Low | No dependency automation (Iteration-1 backlog #11). | `.github/dependabot.yml` | Weekly pip (grouped minor/patch, limit 5) + GitHub Actions updates. Note: pip bumps must be mirrored into `pyproject.toml` (see its mirror comment). |

Tests: +3 in `tests/test_security_hardening.py` (pin values, per-kind cache
rules, vercelignore secret/runtime assertions). No routing/build-command
changes — production routing is proven and fragile (see PR-001/PR-005
history); `cleanUrls` deliberately **not** enabled (308 churn on
`/app.html` etc. for cosmetic gain, unverifiable here).

## Backlog (prioritized, unfixed)

1. **Strict CSP** — blocked by inline scripts in `aegis/static/admin.html`,
   `aegis/static/superadmin.html` (+ inline handlers/styles). Move inline JS
   to files, then ship `script-src 'self'` with nonces/hashes. (`aegis/api/app.py`
   observability middleware currently sends the frame/object subset only.)
2. **Real client IP** — throttles key on `request.client.host`; behind the
   Vercel proxy that may be the proxy itself. Trust platform-set
   `x-real-ip` only when deployed behind Vercel. (`aegis/api/app.py::_client_ip`)
3. **Persist ZIP guard notes** — `meta.skipped_files` exists only on the
   immediate upload response; later `GET` detail and job-completion views
   lose it. Needs storage (scan meta column or a files table row).
4. **Tokens in `localStorage`** (`aegis/static/js/api.js`) — any XSS becomes
   session theft. Migrate to HttpOnly cookies + CSRF tokens (major, plan it).
5. **bcrypt 72-byte truncation** (`aegis/security.py`, `aegis/api/schemas.py`
   allows 128 chars) — passwords past 72 bytes are silently ignored beyond
   the truncation point. Enforce a byte-length ceiling at registration and
   say so in the UI; consider Argon2id migration.
6. **Monolith** — `aegis/api/app.py` is ~4,500 lines / ~150 routes. Split by
   domain (auth, scans, admin, api-product) into routers; improves review
   and test locality. (`aegis/db.py` at ~1,500 lines is next.)
7. **Silent SQLite fallback** — malformed `DATABASE_URL` boots on ephemeral
   SQLite (`aegis/db.py`, health reports it). Add a fail-fast production flag.
8. **Workflow branch push** — `commit_to_branch` workflows hold
   `contents: write` and can push to any named branch, incl. `main`,
   bypassing PR checks. Restrict to non-protected branches or a manual
   environment approval.
9. **RLS `FORCE`** — verified enabled everywhere, but `relforcerowsecurity=
   false`: the app's connecting role bypasses RLS (by design; authorization
   lives in the API layer and is well tested). Confirm that role is
   least-privilege (not `supabase_admin`) in production.
10. **Coverage gate** — CI runs tests but no coverage measurement; add
    `pytest-cov` with a floor so new endpoints can't land untested.
11. ~~Dependency automation~~ — **done in Iteration 2** (`.github/dependabot.yml`);
    pip PRs must be mirrored into `pyproject.toml` per its sync comment.
12. **Split-origin CORS operators** — anyone relying on the old `*` default
    with a separately hosted frontend must now set `CORS_ORIGINS` explicitly
    (announce in release notes).

## Known limitations (unchanged this iteration)

- Production Vercel project/env configuration not verified (connector token
  scope) — only public `/api/health` and Supabase state were verified.
- Redis disabled in production ⇒ rate limits and login throttles are
  per-process memory counters (multi-instance serverless can multiply the
  effective budget). Enabling the Redis path fixes this; the TTL bug that
  would have broken it is fixed.
- Background jobs disabled in production (no Redis) ⇒ scans run inline
  within the Vercel function timeout.
- UI/browser test harnesses require Chrome/jsdom in CI; not executed here.
