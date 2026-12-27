# Test Report

Latest full validation run: **2026-12-27 (engineering recovery: prod auth incident, branch `arena/f62f434b-aegisreview-ai`, PR #81)**. Environment: Python 3.11 venv (`requirements-dev.txt`),
Node 22, SQLite test DB unless noted. Sandbox network is restricted to
GitHub/PyPI/npm — anything needing `api.vercel.com` or Google Fonts is
marked accordingly.

| Suite / check | Command | Result |
|---|---|---|
| Backend (full) | `pytest tests -q` | **539 passed**, 1 upstream warning (Starlette TestClient deprecation). Count is on the PR #81 + main merged tree (2026-12-27 reconciliation: Resend transport + recovery guards). |
| Hardening subset | `pytest tests/test_security_hardening.py` | **18 passed** — ZIP containment/caps/symlink, capped reads, CI-gate budget, Redis TTL, login clearing + timing path, headers, CORS default, OpenAPI ids, Vercel pins, **buildCommand ≤256**, build-script staging/stamping, cache rules, vercelignore |
| Vercel config | JSON parse + length asserts | `buildCommand` 28 chars, `installCommand` 31 chars — within the 256-char schema limit (regression: 497 at `18027aa`-era commits) |
| Vercel CLI | `vercel build` (CLI 69.10.0, scratch copy) | **Blocked by sandbox**: `Couldn't reach api.vercel.com` before validation — CLI schema validation of the fixed file is **not** evidenced here |
| Vercel preview deployment | PR #74 GitHub check rollup | **SUCCESS** — preview of `28f6d0d` built and READY (Vercel check `pass`); preview body is SSO-walled (`all_except_custom_domains`), so content was not fetched. Production deploy pending merge |
| Production build | `bash scripts/vercel_build.sh` | **BUILD_OK** — `public/` staged, `?v=<sha>` stamped (11 refs in `app.html`); idempotent on re-run (unit-tested) |
| Frontend syntax | `node --check aegis/static/js/*.js` | Clean |
| Frontend jsdom harness | `tests/ui/assert_app_e2e.js` (seeded local server) | **23 passed, 0 failed** |
| Frontend onboarding | `tests/ui/assert_onboarding.js` | **47 passed, 0 failed** |
| Frontend UI-23 | `tests/ui/assert_ui23.js` | **All checks passed** |
| Frontend console | `tests/ui/console_check.js` | **No console/jsdom errors** on public pages |
| Live server smoke (local) | curl vs uvicorn (SQLite) | `/api/health` 200 with nosniff/SAMEORIGIN/HSTS/Referrer/CSP; `/`, `/app`, `/demo`, `/admin` 200; ZIP upload 1 file scanned, slip entry blocked+reported; CI gate vuln→409, clean→200 |
| Supabase (production, read-only) | connector health + schema queries | db/rest/auth `ACTIVE_HEALTHY`; 29 public tables, RLS enabled on all; applied migrations match `supabase/migrations/` |
| Supabase Storage policies | `pg_policies` full predicates (2026-12-27) | **Bug found & fixed live**: original `aegis_storage` policies had `bucket_id='<policy name>'` (format `%1$s` bug); corrective migration `20261227080227` applied via Supabase migration history and re-verified — all 4 now `bucket_id='<bucket>'`, owner-folder predicate intact, zero `anon` policies, 0 objects affected. Repo regression test added |
| Supabase RLS (all public tables) | `pg_class.relrowsecurity` + grants audit (2026-12-27) | Advisor lint 0013 flagged `public.projects`; live check showed all 29 public tables already RLS-enabled with no anon/authenticated DML grants (lint requires RLS off **and** REST SELECT — cannot fire on this DB; stale cache/other DB). Dynamic migration `20261227080558` applied anyway (ENABLE RLS via `pg_class` loop on every public table, REVOKE ALL + default-privileges revoke for REST roles) and verified: 0 tables without RLS, 0 REST-role grants, db/rest/auth healthy. No FORCE by design (postgres is BYPASSRLS; backend is the authz layer). `init_db()` now enforces at startup on PostgreSQL; regression tests added |
| Production site | `GET https://aegisreview-ai.vercel.app/api/health` | `status ok`, v2.6.0, PostgreSQL pooler, no fallback (pre-fix build — this branch not yet merged) |
| Auth recovery regressions (new) | `tests/test_auth_recovery.py` (3) + `tests/ui/assert_superadmin_spa.js` (7 jsdom) | **All passed** — forgot sends real mail without PUBLIC_ORIGIN; DB-fallback auth writes 503; health scrubs DSN host; super_admin SPA console renders |
| Real-HTTP auth matrix (recovery) | booted server + local SMTP sink (`/tmp/repro_auth.py`, not committed) | **25/25** — register/login/refresh/logout-all epoch, super-admin login + API, forgot→mailed token→reset→old pw dead/new pw works/single-use, unknown-email uniformity, GIS garbage rejected |
| Real-HTTP product smoke (recovery) | booted server (`/tmp/repro_product.py`, not committed) | **16/16** — project persist, snippet+ZIP scans w/ findings, real %PDF + history, cross-user isolation |
| Developer approvals (new) | `tests/test_developer_approvals.py` (15 tests) | **All passed** — register→pending→approve (subset/defaults) → effective-permission enforcement (review queue, AI support, diagnostics, verdicts) → granular revoke → suspend/reactivate → full revoke + re-apply; Super-Admin-only guards, self-approval block, cross-user isolation, suspended assignment exclusion |
| Lint | `ruff check aegis tests api` | Clean |

**Coverage notes / gaps**

- The failing commits' 497-char command was reproduced from the GitHub API
  (`contents/vercel.json?ref=…`) and measured directly — root-cause
  evidence, not inference.
- Docker/Terraform/Kubernetes CI jobs were not run (no Docker/Terraform in
  sandbox); they remain CI-only.
- Playwright screenshot capture not run (no Chrome in sandbox).
- Preview deployment of this fix **verified green** via PR #74's Vercel
  check; production deployment still pending merge to `main` + prod-smoke
  — see backlog P0.

## Merge reconciliation (2026-12-27, PR #81)

