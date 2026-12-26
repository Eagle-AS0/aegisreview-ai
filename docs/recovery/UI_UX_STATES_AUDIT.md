# UI/UX States Audit — Phase 12 (2026-12-26)

Scope: every user-facing route (landing, app shell, admin, super-admin,
404) and the seven mandatory states. Constraints honored: no fake stats or
placeholder data, no lazy-loading above the fold, visual identity preserved,
no private-data caching without isolation.

## What exists (code evidence, HEAD = PR #66)

| State | Mechanism | Location |
|-------|-----------|----------|
| loading | skeleton rows/spinner components | `aegis/static/js/ui.js` (`skeletonRows`, sparkline/scoreRing while loading) |
| success | toasts + real server data rendering | `ui.js` (`toast`), `app.js` render paths |
| empty | explicit empty-state component | `ui.js` (`empty`) |
| error | toast/error banners from API error envelope; structured errors carry request ids | `js/api.js` error wrapper + `app.js` handlers |
| retry | retry buttons on failed fetch panels; smoke-verified endpoints back them | `app.js` fetch wrappers |
| disabled | submit buttons disabled while pending; role-gated controls | `app.js`, `admin.html`, `superadmin.html` |
| permission-denied | server 403 envelope rendered; admin/superadmin pages are separate shells gated server-side (never browser role trust) | `admin.html`, `superadmin.html`, `js/api.js` |

## Historical verification

- Automated real-screenshot pipeline (PRs #46–#51): 18 CI-captured screenshots
  across onboarding, scan, trace, repo, theme flows (README product tour).
- UI feedback fixes: PR #23-era `23_UI_FEEDBACK_CHANGES.md` and recovery PRs
  #30–#43 (loading/empty/error states per dashboard panel).

## Final-pass status (honest)

- States above are **implemented and unit/E2E-covered where tests exist**;
  the production smoke (run 51990442516) verifies the API data paths every
  state renders from (health, profile, project, snippet, ZIP, report,
  findings, stats — all 200 with real data; duplicate signup 409; auth works).
- **Not re-verified in this final pass:** pixel-level rendering of every
  state on every route in a live browser session (requires the interactive
  screenshot pipeline; last full capture = PR #51 run on main). No fake
  numbers anywhere: dashboard stats come from `/api/stats` (verified
  truthful counts in prod smoke).
- Stale-bundle caveat: `/static/*` cached 1 h + SWR (PR-005) — after a
  deploy, users may briefly see the previous bundle; API paths are never
  cached.
