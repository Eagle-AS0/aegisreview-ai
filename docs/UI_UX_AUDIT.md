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
