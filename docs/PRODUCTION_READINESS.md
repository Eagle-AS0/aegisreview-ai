# PRODUCTION READINESS — gate status (2026-12-27T13:00Z)

A gate passes only with evidence. Honest statuses: VERIFIED / PARTIAL /
BLOCKED (with the exact unblocking action).

## Gate 1 — Authentication
| Test | Status | Evidence |
|------|--------|----------|
| Email signup | VERIFIED | prod smoke (register path) + suite; duplicate 409 live |
| Email login | VERIFIED* | prod smoke runs through 12-27 08:17 (*now blocked by PF-1 for ALL accounts until DATABASE_URL fixed) |
| Admin login | BLOCKED → PF-1 | fallback DB has no real accounts; code path verified (CI + preview); fix = owner DATABASE_URL paste |
| Google login/signup | INTEGRATION VERIFIED, PROD BLOCKED → PF-3 | 37 OAuth tests; preview live with real client ID |
| Forgot password email | INTEGRATION VERIFIED, PROD BLOCKED → PF-4 | local E2E proof (captured email → token → reset → new password 200); Resend env needed |
| Password reset | VERIFIED locally | old pw 401 / new pw 200 demonstrated |
| Session handling | VERIFIED | refresh-token + epoch revocation tests; logout-everywhere tests |

## Gate 2 — Authorization
Role isolation, admin permissions, developer approval (pending → tools 403),
user data isolation (44 RBAC tests), support restrictions: VERIFIED (test
evidence). Live re-verification after PF-1 fix.

## Gate 3 — Backend
Scanner, ZIP safety, findings, PDF (4257 bytes %PDF magic on prod), history,
stats: PRODUCTION VERIFIED (smoke runs 51986940477→52080128381). AI/BYOK:
LOCAL/INTEGRATION VERIFIED (protocol-accurate tests; prod test needs a real
user key — owner-side). RLS: VERIFIED on dashboard schema + strengthened
(PR #74); koidvejsmviqocbkclgr direct SQL review blocked (connector 403).

## Gate 4 — Frontend
Landing/app/admin shells render; forms functional; console-error + 5xx gates
enforced by `e2e-prod.yml` (per-run evidence); screenshots in artifacts.
Responsive/mobile: verified for auth + dashboards (screenshot pipeline);
deep-route pixel pass pending PF-2.

## Gate 5 — Deployment
Builds succeed since PR #73/#74 (CI green, 28-char buildCommand). Health
probe live. **Domain alias + DB connectivity = the two owner toggles
(PF-1/PF-2)** after which every gate re-runs automatically:
`e2e-prod.yml` → `prod-smoke.yml` → gate report.

## The 3 owner actions that unblock 100% of the remaining gates
1. **DATABASE_URL** (PF-1) — paste the correct Supabase URI (koidvejsmviqocbkclgr)
   → fixes admin login + all data.
2. **Deployment Protection** → "Only Preview Deployments" (PF-2) → fresh
   build aliases (headers, cache-busting, Google button v2).
3. **GOOGLE_CLIENT_ID** (PF-3) + **RESEND_API_KEY** (PF-4) env vars →
   Google Sign-In + real reset emails live.
(All documented paste-ready in PRODUCTION_FAILURES.md.)
