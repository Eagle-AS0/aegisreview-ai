# Authentication & Onboarding — Test Record (§17)

Every scenario below was **actually executed** against this codebase before
being recorded. No scenario is marked complete on the strength of
configuration alone. Server-side scenarios ran under pytest
(`tests/test_onboarding.py`, 16 checks + `tests/test_auth_flows.py`,
`tests/test_oauth.py`); UI scenarios ran in the jsdom harness
(`tests/ui/assert_onboarding.js`, 47 checks — real SPA, real server, real API);
live-provider flows are classified honestly.

**Test environment:** fresh harness server (SQLite, registration on, SMTP off),
plus the full suite (`pytest tests/` → 428 passed) and CI's real-Redis jobs-e2e.

| # | Scenario | Result | Evidence |
|---|---|---|---|
| 1 | New User email signup | **PASS (tested)** | `test_user_signup_and_developer_application` → role `user`, no application, onboarding flag `false`; UI: type cards → profile wizard (jsdom B/D) |
| 2 | New Developer application | **PASS (tested)** | register `role:"developer"` + profile → account `user` + `developer_requests.status=pending`; UI headline gate blocks empty headline (jsdom B) |
| 3 | Developer pending approval | **PASS (tested)** | pending applicant: role stays `user`, `GET /api/admin/developer-requests` → 403, dashboard shows "Pending approval" banner, nav carries no developer entries (jsdom E) |
| 4 | Developer approval by Super Admin | **PASS (tested)** | `POST /api/admin/developer-requests/{id}/approve` (Super-Admin-only) → role `developer`, status `approved`, developer review surface answers |
| 5 | Developer rejection | **PASS (tested)** | reject with note → status `rejected`, role stays `user`, `can_resubmit=true`, resubmit → `pending` again |
| 6 | Google first-time login | **PASS (tested, mocked provider) — live provider BLOCKED (owner credentials)** | `test_oauth_first_time_login_needs_onboarding_and_stays_user`: new account, role `user`, onboarding wizard includes account-type step, choosing Developer submits an application. Live E2E needs real Google client credentials (docs/OAUTH_CONFIGURATION.md runbook) |
| 7 | GitHub first-time login | **PASS (tested, same flow/pipeline) — live provider BLOCKED** | same code path as Google (`find_or_create_user`); live E2E requires owner-issued GitHub OAuth app |
| 8 | Existing OAuth account login | **PASS (tested)** | `test_oauth_existing_account_preserves_role_and_status` + `…_not_demoted_by_oauth`: roles preserved, never overwritten by provider claims |
| 9 | Forgot password | **PASS (tested)** | `test_forgot_password_is_uniform_and_sends_link`: known/unknown addresses get the **same** generic answer (no enumeration); mail carries single-use link, never a password |
| 10 | Valid password reset | **PASS (tested)** | `test_reset_flow_and_single_use`: new password works, old password dead |
| 11 | Expired password reset link | **PASS (tested)** | `test_reset_expired_and_invalid_tokens` (backdated token → 400 "expired"); server row expiry enforced (incl. SQLite naive-datetime normalization) |
| 12 | Invalid password reset link | **PASS (tested)** | forged token → 400; token from another user rejected; UI reset screen shows a clear error and routes back to login (jsdom C) |
| 13 | First-time profile completion | **PASS (tested)** | `PATCH /api/auth/onboarding` sets profile fields + `onboarding_completed=true`; avatar validated (type + ≤256 KB → 422 otherwise); wizard progress → save → done (jsdom D) |
| 14 | Returning user login | **PASS (tested)** | login works normally; onboarding does **not** re-block (flag stays complete); welcome overlay shown once, dismissed state persists (jsdom D) |
| 15 | Returning developer login | **PASS (tested)** | approved developer re-login keeps role `developer`; deep links never hijacked by the wizard (gate runs once, home paths only) |
| 16 | Incomplete profile recovery | **PASS (tested)** | `/api/auth/me` always carries `onboarding_completed`; abandoning the wizard returns the user to it exactly once; "Skip for now" marks complete without forcing data entry |
| 17 | Role-based dashboard redirection | **PASS (tested)** | `ROLE_HOME` per role + server-side role source (`/api/auth/me`); UI redirect verified for user (wizard→dashboard) and pending developer (banner surface) |
| 18 | Unauthorized role access | **PASS (tested)** | applicant cannot list/approve/reject applications (403); user cannot set developer review statuses; Super-Admin gates enforced (`test_pending_developer…`, `test_super_admin_approval…`) |
| 19 | Account linking & duplicate handling | **PASS (tested)** | linking by verified e-mail / (provider, sub) — no duplicates; unverified provider e-mails refused (anti-takeover); `tests/test_oauth.py` suite (14 checks) |
| 20 | Logout & session expiration | **PASS (tested)** | change-password + reset bump `session_epoch` → old access **and** refresh tokens 401; "Sign out everywhere" revokes all sessions; refresh-failure ends session gracefully |

## Settings page (§G) — UI-verified (jsdom E)

- Profile edit incl. optional picture (≤256 KB data-URL), display name,
  organization, country, profession, developer fields, short description.
- Account type + developer-application status displayed; **role inputs are
  server-owned and rendered disabled** — no user-editable permissions.
- Change password (revokes other sessions), connected Google/GitHub accounts
  with disconnect (blocked while it is the only login method) and connect.
- "Sign out everywhere", "Replay intro", account-deletion request routed to
  the support-ticket workflow (data/retention review by an admin — never an
  instant wipe).

## Honest limitations

- **Live Google/GitHub E2E is BLOCKED** on owner-created OAuth client
  credentials; the full callback pipeline is exercised end-to-end by mocked
  provider seams (`tests/test_oauth.py`, `test_onboarding.py`). Setup runbook:
  `docs/OAUTH_CONFIGURATION.md`.
- **Email delivery depends on SMTP configuration.** With SMTP unset the
  forgot-password endpoint answers honestly ("Self-service email reset is not
  configured…") and the UI shows that text — never a pretend "sent". With SMTP
  configured (env vars documented in docs/ENVIRONMENT_VARIABLES.md) the full
  link flow works; the reset link/token pipeline itself is fully tested via
  `tests/test_auth_flows.py` (SMTP patched in tests).
- Support and admin roles are never self-selectable (§C security rule) —
  enforced by schema (422) and by UI (support card removed).
