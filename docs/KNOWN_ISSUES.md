# Known Issues & Open Items — v2.4.0

Issues discovered by the complete functional audit that are **resolved** are documented in [`COMPLETE_APPLICATION_AUDIT.md`](COMPLETE_APPLICATION_AUDIT.md) / [`INTERNAL_SERVER_ERROR_FIXES.md`](INTERNAL_SERVER_ERROR_FIXES.md). This page lists what remains, honestly.

## 1. Open — need clarification (not code defects)

### 1.1 “PR” for the Support role — UNRESOLVED, FLAGGED
The requirements mention a “**PR**” permission/step for Support. Grep across every document in the repository (README, all 12 numbered docs, REQUIREMENTS_AUDIT, FINAL_REPORT, this repo's data-flow descriptions) finds **no definition** of “PR” in the Support context. Candidates a reader might guess (pull-request gate, “public response”, a PDF flow id) are **not** supported by any document, so per the audit instructions **nothing was invented**:
* No code, permission or UI element was added for “PR”.
* The flag is recorded here and in [`ROLE_PERMISSION_MATRIX.md`](ROLE_PERMISSION_MATRIX.md).
* **Needed from the product owner:** one sentence defining “PR” for Support; the permission matrix will be updated the moment it is defined.

### 1.2 Demo landing-page statistics
The public landing page renders aggregate, clearly-labelled platform statistics (rules count, language count) — these are engine facts, not user data, and are marked as such. No fake user/testimonial numbers exist anywhere.

## 2. Open — deployment-side (owner action, not code)

| Item | State | What is needed |
|---|---|---|
| Super-Admin bootstrap on production | `super_admin_exists: false`, `bootstrap_configured: false` on the last live health check (2026-12-24) | the deployment owner sets `SUPER_ADMIN_EMAIL` + `SUPER_ADMIN_PASSWORD` (or the bootstrap env) in Vercel; server-side bootstrap then creates exactly the one Super Admin. The sandbox cannot write Vercel envs (API denies it) |
| SMTP for verification/reset e-mails | configured at deploy time | owner sets SMTP env vars; flows are unit-tested |
| Real-provider AI review smoke in production | requires a user's own key | fail-closed path verified (503); billable calls intentionally not made from the sandbox |

## 3. Accepted limitations (pre-existing, documented, unchanged this round)
* `KNOWN_LIMITATIONS #7` — Project Intelligence is partial (language/dependency/file inventory only).
* PDF export renders raw markdown styling for fix hints (cosmetic, documented in prior rounds).
* Human-review events generate notifications; chat messages intentionally **do not** create notifications (the nav badge covers unread chat) — deliberate, to avoid notification noise.
* Two upstream warnings in pytest output: duplicate OpenAPI operation id (`oauth_callback`) and a FastAPI UserWarning — harmless, upstream tooling noise.

## 4. Security posture notes (no open findings)
The audit's security battery (IDOR cross-user, role escalation from every role, unsafe-upload guards, key-leakage sweeps, login abuse, existence-hiding 404s) all passed — see [`QA_TEST_REPORT.md`](QA_TEST_REPORT.md) §1 rows 3/5/16/17/18. No unresolved security finding remains from this round.
