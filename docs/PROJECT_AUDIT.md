# PROJECT AUDIT — AegisReview AI

Rolling audit state of the whole project. This file is the **discovery/audit
layer** of the autonomous engineering loop; issues move to
`ENGINEERING_BACKLOG.md` (actionable) or `PRODUCTION_RECOVERY_TRACKER.md`
(recovery incidents, with root-cause evidence). No claim of "working"
without evidence.

Last audit: **2026-12-27 (Iteration 1)** · HEAD at audit: PR #69 branch ·
production verified via health probe + smoke run 51990442516 (10/10).

## Audit scope covered so far

| Area | Depth | Result | Evidence |
|------|-------|--------|----------|
| Deployment pipeline (Vercel) | deep | domain-pin fixed; **Iteration 2: inlined buildCommand broke schema (>256 chars) — logic moved to scripts/build_static.sh** | tracker PR-001/PR-014; owner dashboard report |
| Database schema vs models | deep | drift incident found & fixed; generic reconciler + regression tests | tracker PR-002; `tests/test_schema_drift.py` |
| Prod DB identity | resolved | `koidvejsmviqocbkclgr` (owner-confirmed); dashboard project is staging | tracker PR-009 |
| Upload/ZIP security | deep | caps, zip-slip, nested-archive guards verified | `tests/test_api.py` ZIP suite |
| RBAC / roles | deep (tests) | 44 RBAC tests; server-side enforcement confirmed | `test_rbac_matrix`, `test_super_admin_rbac` |
| HTTP security headers | **Iteration 1** | **missing → added** (nosniff, frame, referrer, HSTS); CSP deferred pending inline-script audit | `tests/test_api.py::test_security_headers_on_api_and_pages` |
| Static asset freshness | **Iteration 1** | **stale-bundle window → closed** (cache-busting on all served HTML, function + build-time) | `tests/test_api.py::test_page_assets_are_cache_busted` |
| Dependency CVEs | automated | pip-audit gate already in CI (`ci.yml`) — no duplication | `.github/workflows/ci.yml` |
| Findings pagination | verified | `GET /api/findings?limit=` exists | `app.py` |
| Report formats | verified | HTML/MD/SARIF/JSON/PDF supported | `app.py`, `exporters.py` |

## Not yet deeply audited this iteration (honest)

- CSP feasibility (inline scripts/styles audit across 5 HTML shells).
- Direct SQL review of prod `koidvejsmviqocbkclgr` (RLS, migrations,
  indexes) — blocked: connector account has no access to that project org.
- Frontend bundle size & per-page request audit (static JS ~hand-written,
  low suspicion; measured audit pending).
- Report list/download route auth edge cases beyond owned_scan checks
  (covered by RBAC tests, not exhaustively).
- Accessibility (a11y) pass on the SPA shells.
