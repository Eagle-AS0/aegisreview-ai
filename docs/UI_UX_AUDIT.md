# UI/UX AUDIT (2026-12-27)

Method: route-by-route shell inspection + state-machinery review + browser
E2E (screenshots via e2e-prod.yml artifacts) + historical CI screenshot
pipeline (PR #46–#51, 18 captures).

## State coverage (seven mandatory states)
loading (skeletonRows/spinners) · success (toasts after server confirm) ·
empty (explicit component) · error (structured messages + request ids) ·
retry (failed-panel retry actions) · disabled (submit locks + spinner) ·
permission-denied (server 403 envelopes rendered; admin/superadmin separate
shells). Strength meter + show/hide + matching on register AND reset forms.

## Fixed this recovery phase
- Flagship "Continue with Google" (full-width row, official G mark,
  hover/active/focus, aria-label) — PR #86.
- Reset form strength meter (was register-only) — PR #83.
- Forgot link honest states incl. admin-reset guidance — PR #83/#85.
- Stale-bundle window closed (?v=<sha> busting) — PR #69/#73.
- Custom 404, noindex on private shells, responsive oauth grid.

## Known gaps (tracked, not hidden)
- Full pixel-level pass across every deep route pending fresh alias (PF-2);
  screenshots gate on it.
- Console-error budget: enforced by e2e gate (currently 0 on landing/app
  auth screens; re-verified per run).
- a11y deep pass (keyboard/focus order beyond forms) = backlog B-8.

---

## Addendum — PR #81 recovery audit detail (2026-12-27)

Detailed findings from the parallel recovery session, merged into this canonical document to avoid divergent duplicates (root-level copies removed).

Method: jsdom execution of the real SPA against a live server (existing CI
harnesses + one new regression harness), plus code inspection of every
view. Honest scope note: this sandbox has no Chrome, so visual pixel-level
review is via DOM/structure assertions in jsdom, not screenshots. A
Playwright visual pass remains on the backlog.

## 1. Fixed in this iteration

| # | Issue | Location | Fix | Evidence |
|---|---|---|---|---|
| U-1 | Super Admin locked out of SPA admin console ("Admin privileges required") and landed on user dashboard | `app.js` `ROLE_HOME`/`ROLE_NAV`/`renderAdmin` | super_admin home=admin, nav alias, guards accept super_admin (also developer workspace + support guards) | `tests/ui/assert_superadmin_spa.js` 7/7 (new CI step) |
| U-2 | (Developer Management surfaces shipped previous iteration) | SPA admin tab + `/admin` panel | — | jsdom app E2E + superadmin harness (tab presence) |

## 2. Verified working (jsdom, real SPA + live API)

- Auth screen honesty: no OAuth button rendered while providers
  unconfigured; login/register/reset forms with inline validation,
  password visibility toggle, loading spinners, server-truth error text.
- Role shells: user rail has no developer/admin items; role-isolation
  checks pass; support/developer/admin shells boot without JS errors.
- Onboarding suite (47 checks): account-type choice, developer
  application pending state, profile fields, settings role fields read-only.
- Public pages (ui23 + console_check): no console errors on `/`, `/app`,
  `/api`, `/security-guide`, `/how-it-works`, `/features`, `/demo`.
- Developer approval surfaces: pending/rejected/info/suspended/revoked
  banners with reasons; resubmit/re-apply from Settings; permission
  pickers at register/onboard/settings.
- Admin surfaces (SPA + `/admin`): users, projects, scans, tickets,
  API customers, logs, settings tabs functional against real APIs.

## 3. Design-system notes (current state)

- Single token set (`aegis/static/css/tokens.css`) drives SPA + consoles;
  Inter/JetBrains Mono; consistent panels/tables/badges/buttons.
- Remaining polish candidates (backlog, not blockers): JS minification/
  bundling step, screenshot-based visual regression, mobile drawerQA on
  device, chart empty-state consistency.

## 4. Known UI limitations

- Provider buttons appear only when configured server-side (by design).
- The standalone `/admin` and `/superadmin` consoles intentionally lag
  the SPA in features (Developer Management exists in both; deeper parity
  is a gradual migration, tracked in backlog).
