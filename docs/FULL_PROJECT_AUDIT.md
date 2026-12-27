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
