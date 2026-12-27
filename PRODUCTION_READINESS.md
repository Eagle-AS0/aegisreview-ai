# PRODUCTION READINESS — gate checklist (2026-12-27)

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
