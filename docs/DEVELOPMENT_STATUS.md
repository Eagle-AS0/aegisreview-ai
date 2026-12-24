# DEVELOPMENT STATUS — AegisReview AI

**Last updated:** 2026-12-24 (later) · **Version:** 2.3.0 **DEPLOYED** — PR #22 (human review workflow, `9c39000`) and PR #23 (report provenance, `6e14046` → main CI success) both MERGED. Live health: `"version":"2.3.0"`, postgresql, migrations applied at boot.
Suite size now **376 passed**. Next work item: R-9 (Project Intelligence Engine), then R-10 (beginner/technical explanation modes), R-15 (review notifications).

Statuses used below: `NOT_STARTED | IN_PROGRESS | IMPLEMENTED | TEST_FAILED | BLOCKED_EXTERNAL | VERIFIED_LOCAL | VERIFIED_STAGING | VERIFIED_PRODUCTION | ACCEPTED_LIMITATION`.
`IMPLEMENTED` means the code exists and its tests pass — it is **not** the same as `VERIFIED_*`, which requires evidence from a running system (local smoke server, preview, or production).

---

## How to resume work

1. `git log --oneline -5` and `gh pr list` to see where the branch stands.
2. Read this file's register below — do not trust stale statuses blindly; re-run the listed test command for anything you are about to build on.
3. Work the highest-priority item whose status is `NOT_STARTED`/`IN_PROGRESS`, following the loop: Inspect → Implement → Test → Debug → Retest → Regression → Verify → Document → Continue.
4. Full pytest run: `/tmp/venv/bin/python -m pytest -q` (≈2 min; **371 tests** as of this update). Frontend harness: `node .cache/uitest/assert_reviews.js` against a smoke server on port 8123 (see TESTING.md).
5. Never push directly to `main`, never force-push, never commit secrets.

---

## Requirement register

Priority order follows the master prompt: repo health → auth/RBAC → DB → ingestion → scan lifecycle → deterministic scanning → BYOK → findings → **human review** → support → reports → dashboards → UI → production.

### DONE — verified

| ID | Requirement | Status | Where | Evidence |
|----|-------------|--------|-------|----------|
| R-1 | Repo health, build, tests | VERIFIED_LOCAL | — | 371 passed (2026-12-24) |
| R-2 | Auth: register/login/refresh, session, server-side roles | VERIFIED_LOCAL + VERIFIED_PRODUCTION (v2.2.0 live) | `aegis/security.py` | tests/test_auth_flows.py; live /api/health |
| R-3 | RBAC: 5 roles, 26 permissions, all enforced by endpoints | VERIFIED_LOCAL | `aegis/db.py`, `aegis/security.py` | tests/test_super_admin_rbac.py (32 tests incl. "every permission enforced by a real endpoint") |
| R-4 | BYOK AI provider config (encrypt at rest, test connection, 6 honest statuses) | VERIFIED_LOCAL + VERIFIED_PRODUCTION | `aegis/crypto.py`, `aegis/providers.py`, `aegis/byok.py`, `/settings/ai-provider` | 41 tests; live /api/ai/providers v2.2.0 |
| R-5 | Support + Developer AI-config ticket workflow | VERIFIED_LOCAL | `aegis/api/app.py` support/developer routes | tests/test_byok_ai_provider.py; UI harness assert_staff.js 34/34 |
| R-6 | Deterministic rule engine (53 rules, suppressions) | VERIFIED_LOCAL | `aegis/engine/` | tests/test_engine.py |
| R-7 | ZIP/repo/snippet scanning with traversal + bomb safety | VERIFIED_LOCAL | `aegis/api/app.py` (upload routes), `aegis/repofetch.py` | tests/test_api.py, test_repofetch.py |
| R-8 | **Human developer review (Layer C) — the core differentiator** | VERIFIED_LOCAL + **DEPLOYED** (auth-gated endpoints not exercised on prod — no outbound POST from sandbox; owner can verify with real accounts) | `aegis/db.py` (ReviewRequest, FindingVerification, ReviewMessage, verification states), `aegis/reviews.py`, review routes in `aegis/api/app.py`, SPA `reviews`/`review-detail` views | tests/test_human_review.py; .cache/uitest/assert_reviews.js all PASS 2026-12-24 |
| R-8a | Review request creation on own scan only; findings → `pending_human_review` | VERIFIED_LOCAL | `review_service.create_request` | test_human_review.py::TestReviewRequestCreation |
| R-8b | Admin-tier routing (assign active Developers); Support excluded | VERIFIED_LOCAL | `assign_review` via `admin_permission("reviews.manage")` | test_human_review.py::TestAssignment |
| R-8c | Assignment is the authorization boundary: unassigned Developer gets 404 (existence hidden), cannot verify | VERIFIED_LOCAL | `review_service.may_view/may_perform` | TestVisibility, TestVerdicts |
| R-8d | Verdicts attributed (who + when); false_positive updates triage status; admins cannot fabricate verdicts | VERIFIED_LOCAL | `review_service.record_verdict` | TestVerdicts::test_verified_verdict_attributes_the_developer, test_admin_cannot_fabricate_verdicts |
| R-8e | Completion: unjudged findings revert to `automated`; never implies a human checked them | VERIFIED_LOCAL | `review_service.complete` | TestCompletion::test_complete_sets_summary_and_unjudged_revert |
| R-8f | Retest tracking: verified finding absent from a later scan → `retest_required` | VERIFIED_LOCAL | `review_service.mark_retest_required` | TestLayerSeparation::test_retest_marks_verified_findings_after_remediation |
| R-8g | UI: request from scan page, queue views, verdict forms, conversation, internal notes hidden from requester | VERIFIED_LOCAL | `aegis/static/js/app.js` (renderReviews, renderReviewDetail, initReviewPanel), `api.js` review methods | assert_reviews.js 36/36 |

### IN PROGRESS / NEXT (ordered)

| ID | Requirement | Status | Next action |
|----|-------------|--------|-------------|
| R-9 | Project Intelligence Engine — Stage 2 structure analysis (language/framework ID, entry points, dependency inventory, structure summary persisted per scan) | IN_PROGRESS | Extend `aegis/engine/` with a structure module; persist summary; surface in scan detail + reports. NOT started in code yet. |
| R-10 | Finding explanation modes: explicit Beginner vs Technical tabs in the SPA (fields exist: why/fix_hint/fix_example; UI shows them inline) | NOT_STARTED | Add a beginner/technical toggle to the finding card |
| R-11 | Reports distinguish automated vs human-verified findings | VERIFIED_LOCAL + DEPLOYED (PR #23) | `aegis/engine/exporters.py` (MD/HTML/PDF badges + "Human review results" section), `rebuild_result` threads verdict notes | TestReportsShowProvenance (6 tests) |
| R-12 | Reviewer access to project source within assigned scope only (currently review thread shows finding snippets; full project browsing not implemented) | NOT_STARTED | Decide scope: finding-level evidence is sufficient for v1 of review workspace |
| R-13 | GitHub OAuth repository connection (least-privilege, token storage) | NOT_STARTED / partially BLOCKED_EXTERNAL (needs a GitHub OAuth app registered by the owner) | Public-URL repo fetch exists (`repofetch.py`); OAuth app creation needs owner action |
| R-14 | Background job queue for large-project analysis (Vercel serverless constraint) | ACCEPTED_LIMITATION | Current scans run in-request with size caps (MAX_UPLOAD_MB=5, MAX_REPO_MB=25); document; revisit with a queue (e.g. Vercel Cron / external worker) |
| R-15 | Notifications for review events (requested/assigned/completed) | NOT_STARTED | `notify()` helper exists; wire into review lifecycle |
| R-16 | Production verification of human review flow | BLOCKED_EXTERNAL until deploy | After merge: verify on https://aegisreview-ai.vercel.app/ with real accounts |

### KNOWN BLOCKERS (external action required)

| Blocker | Needed to resolve |
|---------|-------------------|
| Live `super_admin_exists: false` on production DB | Owner sets `SUPER_ADMIN_EMAIL`/`SUPER_ADMIN_PASSWORD` in Vercel env (dashboard) or provides the live Postgres connection string. Vercel API writes are denied to the agent (verified twice). |
| `USER_KEY_ENCRYPTION_KEY` not set in production | Owner adds it in the Vercel dashboard; until then encryption falls back to HKDF(SECRET_KEY) — functional but less isolated. |
| GitHub OAuth app | Owner registers an OAuth app; redirect URL will be `https://aegisreview-ai.vercel.app/api/auth/github/callback`. |

---

## Database migrations in this change

Additive only (safe on the live Postgres — `create_all` creates missing tables/columns; nothing dropped):

- `findings.verification_state` VARCHAR(24) default `'automated'`, indexed
- `findings.verified_by_id` VARCHAR(32) FK → users(id) ON DELETE SET NULL, nullable
- `findings.verified_at` TIMESTAMP nullable
- New tables: `review_requests`, `finding_verifications` (unique per review+finding), `review_messages`
- `role_permissions` re-seeded with 3 new permissions (`reviews.request.own`, `reviews.perform`, `reviews.manage`)

`_ensure_schema()` handles older SQLite DBs that pre-date the columns; Postgres `ALTER TABLE` for `findings` additions added alongside the existing additive migrations.

## API surface added in v2.3.0

```
POST /api/scans/{scan_id}/review-request      (owner; reviews.request.own)
GET  /api/reviews                             (role-scoped list)
GET  /api/reviews/{id}                        (requester | assigned dev | staff)
POST /api/reviews/{id}/assign                 (admin-tier; reviews.manage)
GET  /api/reviews/{id}/developers             (admin-tier)
POST /api/reviews/{id}/start                  (assigned developer)
POST /api/reviews/{id}/findings/{fid}/verdict (assigned developer ONLY)
POST /api/reviews/{id}/message                (participants)
POST /api/reviews/{id}/request-info           (assigned developer)
POST /api/reviews/{id}/complete               (assigned developer)
POST /api/reviews/{id}/cancel                 (requester)
GET  /api/developer/review-queue              (reviews.perform)
```

Finding responses (scan detail, findings list, review thread) now carry
`verification_state`, `verification_label`, `is_human_verified`, `verified_by_id`, `verified_at`.

## 2026-12-24 — Complete functional audit round (v2.4.0)

- 118-check all-role API probe; 2 real defects found (no GET /api/projects/{id}; ticket creators could not reply/close) — both fixed and re-verified.
- Dependency findings canonicalized to AEGIS-DEPS-001/002 (were DEPS-001/002); finding payloads now carry source/source_label (static | dependency; AI stays a labelled unverified panel).
- New: ProjectMessage table + project chat routes + SPA chat view with unread badges; ticket creator reply/close routes + UI.
- Review fix-verification loop: fix_suggested / fix_submitted / verification_in_progress / resolved / reopened with server-side REVIEW_TRANSITIONS (409 invalid / 403 wrong-role).
- Docs: COMPLETE_APPLICATION_AUDIT, INTERNAL_SERVER_ERROR_FIXES, AI_PROVIDER_AND_MODEL_WORKFLOW, USER_WORKFLOW, DEVELOPER_WORKFLOW, ROLE_PERMISSION_MATRIX, CHAT_SYSTEM, QA_TEST_REPORT, KNOWN_ISSUES; README updated (v2.4.0).
- Verification: pytest 376 passed; API smoke (chat/tickets/transitions/sources) all PASS; jsdom feature harness 27/27; ui23 + console harnesses re-verified.
- Flagged (not invented): "PR" for Support is undefined anywhere in the repo — recorded in KNOWN_ISSUES.md.
