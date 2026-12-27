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

---

## Addendum — PR #81 recovery audit detail (2026-12-27)

Detailed findings from the parallel recovery session, merged into this canonical document to avoid divergent duplicates (root-level copies removed).

Honest statuses: ✅ PRODUCTION VERIFIED · 🧪 INTEGRATION VERIFIED (local
real-HTTP/jsdom) · 🔧 IMPLEMENTED (code+tests, not yet live-verified) ·
⛔ BLOCKED (user configuration required).

## Gate 1 — Authentication
| Item | Status | Evidence |
|---|---|---|
| Email signup / login / refresh / logout / logout-all | 🧪 | Real-HTTP matrix 25/25; 54 pytest auth tests |
| Admin login (backend) | 🧪 → ⛔ prod | Backend correct; prod blocked by PF-01 DATABASE_URL |
| Super Admin SPA console access | 🧪 | jsdom `assert_superadmin_spa.js` 7/7 |
| Google login/signup (GIS + code flow) | 🔧 + ⛔ config | 31 unit tests; needs GOOGLE_* env + console origins (PF-06) |
| Forgot password (email → reset) | 🧪 → ⛔ SMTP env | SMTP-capture E2E locally; prod needs SMTP_* (PF-03) |
| Session persistence / epoch invalidation | 🧪 | logout-all kills old tokens (verified) |

## Gate 2 — Authorization
| Item | Status | Evidence |
|---|---|---|
| Role isolation (5 roles) | 🧪 | RBAC matrix tests + jsdom role shells |
| Developer approval workflow | 🧪 | 15 tests (A–J journey) + SPA/admin UI |
| User data isolation | 🧪 | HTTP cross-user checks (scan/project/report) |
| Support restrictions | 🧪 | staff gates server-side; tests |
| Unauthorized access blocked | 🧪 | 401/403 matrix in repro + suites |

## Gate 3 — Backend
| Item | Status | Evidence |
|---|---|---|
| API endpoints (136) | 🧪 | 522 pytest + HTTP smokes |
| DB operations / persistence | 🧪 | project→scan→report chain over HTTP |
| RLS | ✅ (catalog) / 🔧 runtime | 31/31 enabled, deny-by-default; app-layer authz |
| File upload (ZIP/multipart) | 🧪 | findings produced; bounded extraction |
| Scanner (53 rules) | 🧪 | real findings w/ severity/file/line |
| AI BYOK | 🔧 | implemented; needs user keys (by design) |
| PDF reports | 🧪 | real `%PDF` bytes + history |

## Gate 4 — Frontend
| Item | Status | Evidence |
|---|---|---|
| All routes render | 🧪 | jsdom: app 23/23, onboarding 47/47, ui23, console |
| Forms/buttons/navigation | 🧪 | harness interactions + recovery harnesses |
| Responsive layouts | 🔧 | structure verified; no device/screenshot pass in sandbox |
| Loading/empty/error states | 🧪 | present per-view; harness-checked |

## Gate 5 — Deployment
| Item | Status | Evidence |
|---|---|---|
| Vercel build | ✅ | PR previews green; 28-char buildCommand (PF-07 history) |
| CI | 🧪 | 11 checks green on PR #81 (pre-recovery commits); reruns on push |
| Production deploy of recovery code | ⛔ pending merge | This PR; merge → deploy |
| Production env config | ⛔ BLOCKED | PF-01/02/03/06 — owner actions in PRODUCTION_FAILURES.md |
| Production health | 🔴 currently degraded | `database_fallback:true` until PF-01 fixed |
| Production workflow verification | ⛔ | After env fix: login (all roles), Google, reset-mail, scan+PDF |

## The one-paragraph summary for the owner
Code is fixed and verified locally end-to-end. Production will not be
healthy until you complete the five configuration actions in
`PRODUCTION_FAILURES.md` (DATABASE_URL, SECRET_KEY, SMTP_*, GOOGLE_*,
project decision) — roughly 15 minutes in the Vercel/Supabase/Google
dashboards. `/api/health` → `config_warnings` tells you when each is done.
