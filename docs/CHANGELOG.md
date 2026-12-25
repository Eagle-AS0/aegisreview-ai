# CHANGELOG

All notable changes. Format based on Keep a Changelog; versions are the deployed `VERSION` in `aegis/config.py`.

## [2.6.0] — 2026-12-25 (§17 authentication & onboarding round)

### Added
- Controlled developer onboarding (§C): selecting "Developer" at signup creates a PENDING application — the role stays `user` until the Super Admin approves. New `developer_requests` table, Super-Admin review endpoints (approve / reject / info-required), applicant status + resubmission. Support/admin never self-selectable.
- Guided first-time onboarding (§D): wizard with progress indicator, account-type step for OAuth newcomers, user/developer profile forms (all extras optional, "Skip for now"), done-step with next actions; runs once per account (`users.onboarding_completed`), home paths only, replayable from Settings.
- Account settings page (§G): full profile editing incl. inline avatar, change password (revokes other sessions via `users.session_epoch`), connected Google/GitHub accounts (connect/disconnect, lockout-safe), sign-out-everywhere, account type + approval status, replay intro, account-deletion request routed through the support-ticket workflow.
- Session management (§G): JWTs carry a session epoch; password change/reset/logout-everywhere invalidates every earlier access and refresh token.
- Password reset hardening (§B): server-side single-use enforcement (`password_reset_tokens` table, newest-request-wins, per-link jti), expiry normalized across SQLite/Postgres; uniform anti-enumeration responses.
- Role-specific first-time welcome (§F) with actionable buttons ("Start your first project", …) shown once per browser, dismissible.
- Developer-application status surface: dashboard banner (pending/rejected/info-required) with resubmission.
- docs/AUTHENTICATION_AND_ONBOARDING_TESTS.md — the 20 required scenarios with executed results.
- New/extended tests: tests/test_onboarding.py (16 server-side checks) and tests/ui/assert_onboarding.js (47 UI checks).

### Changed
- Registration no longer grants the `developer` role directly (security rule §C); `support` self-registration removed (422).
- Seeded demo/env accounts are marked onboarded (they are evaluation fixtures, not first-time humans).

## [2.5.0] — 2026-12-24 (§16 infrastructure round)

### Added
- Background scan jobs (§D): Redis-backed queue with per-job claims, retries w/ backoff, dead-lettering, crash reconciliation and retention; `scan_jobs` table (DB = source of truth); `/api/scans/jobs`, `/api/jobs`, `/api/jobs/{id}`, `/api/jobs/status`; SPA queued-upload flow with progress polling; `python -m aegis.worker`.
- Redis rate limiting (§D): login/repo/AI/v1 buckets move to atomic INCR/EXPIRE windows with in-memory fallback when Redis is absent.
- Observability (§H): X-Request-ID middleware, structured JSON logs (`LOG_FORMAT=json`), Prometheus `/api/metrics`, DB/Redis/job health in `/api/health`.
- Docker (§A): multi-stage non-root healthchecked image, `.dockerignore`, Docker Compose dev/integration stack (api/worker/redis/postgres).
- Kubernetes (§B): validated manifests — namespace, configmap/secret template, API+worker deployments with probes/rolling updates, Service, Ingress, HPA, NetworkPolicy, artifact PVC.
- Terraform (§C): reusable modules (Upstash Redis, Vercel project) + dev/staging/production roots; fmt+validate in CI; remote-state and credential rules.
- CI/CD (§I): nine-stage pipeline — lint, tests, security/advisory scans, real-Redis jobs E2E, frontend jsdom E2E, Docker build+smoke, terraform validate, kubeconform, deploy checks.
- OAuth tests (§E): 14 checks — CSRF, cancellation, linking/dedup, anti-takeover (unverified e-mail refused), role safety (never elevated by profile claims), single-use exchange.
- RBAC matrix test (§F): 12 capability×role assertions via real HTTP — CI fails if code and matrix diverge.
- System design docs (§G): 8 documents + 10 Mermaid diagrams; operations guides (DOCKER, REDIS_ARCHITECTURE, OAUTH_CONFIGURATION, ENVIRONMENT_VARIABLES, CICD, KUBERNETES, TERRAFORM, INFRASTRUCTURE status).

### Fixed
- Unused variable flagged in engine evidence builder (`analyzer.py`) and two stale test locals (ruff F-errors now gated in CI).

## [2.4.0] — 2026-12-24 (complete functional audit round)

### Fixed
- `GET /api/projects/{id}` implemented (was 405) — owner / assigned Developer / admins, 404 otherwise.
- Ticket creators can now reply to (`POST /api/tickets/{id}/messages`) and close (`POST /api/tickets/{id}/close`) their own tickets; support-only routes unchanged.
- Dependency findings emit canonical rule ids `AEGIS-DEPS-001/002` (were unprefixed `DEPS-*`), matching the rule catalog; legacy rows still identified.
- Chat thread binding bug (`p.id` → `p.project_id`) that prevented loading conversations from the UI.
- Missing `send` icon (empty glyph on ticket reply button).

### Added
- Project chat (v2.4.0 §7): `project_messages` table, `GET/POST /api/projects/{id}/messages`, `GET /api/chat/unread`, SPA chat view with unread badges; participants = owner + assigned Developer + platform admins.
- Fix-verification loop: `fix_suggested` / `fix_submitted` / `verification_in_progress` / `resolved` / `reopened` review statuses with server-side `REVIEW_TRANSITIONS` (409 invalid move, 403 wrong role) + `/api/reviews/{id}/status` + UI actions.
- Finding source identification: every finding carries `source` / `source_label` (`static` / `dependency`); AI output remains a labelled unverified panel; human verification attributed.
- Nine new audit/workflow docs (see README) and README v2.4.0 update.

## [2.3.0] — 2026-12-24 (branch `arena/38483fe4-aegisreview-ai`, pending merge)

### Added — Human Developer Review (the platform's core differentiator)

- **Data model** (`aegis/db.py`): `ReviewRequest`, `FindingVerification` (unique per review+finding), `ReviewMessage`; `REVIEW_STATES`/`REVIEW_VERDICTS`/`HUMAN_VERIFICATION_STATES` vocabularies; `findings.verification_state` (+ `verified_by_id`, `verified_at`).
- **Service layer** (`aegis/reviews.py`): assignment-is-the-boundary access rules (`may_view`/`may_perform`), verdict recording with attribution, completion that reverts unjudged findings to `automated`, retest tracking.
- **API** (`aegis/api/app.py`): 12 review endpoints (see docs/DEVELOPMENT_STATUS.md). Verdicts are recordable **only** by the assigned Developer; admins route but can never fabricate verification; closed reviews reject writes with 409; unassigned Developers get 404 (existence hidden).
- **RBAC**: new permissions `reviews.request.own` (all roles), `reviews.perform` (Developer), `reviews.manage` (Admin/Super Admin) — each enforced by real endpoints (test-enforced).
- **SPA**: "Human reviews" view for every role; scan-detail "Human developer review" panel with request dialog; review thread with findings, verdict chips, notes/recommendation forms, conversation with internal staff notes (never returned to the requester); developer dashboard "Reviews to verify" tile + queue.
- **Finding provenance in responses**: `verification_state`, `verification_label`, `is_human_verified`, `verified_by_id`, `verified_at` on every finding payload.
- **Tests**: `tests/test_human_review.py` (35 tests) + RBAC updates; full suite 336 → **371**.
- **UI harness**: `.cache/uitest/assert_reviews.js` — 36 assertions covering the complete journey (request → assign → verify → complete → verified badge), all passing against a live server.

### Added — reports distinguish automated vs human-verified findings (§15)

- Engine `Finding` carries verification provenance; `rebuild_result()` threads it (plus the developer's assessment notes) from stored reviews into re-exports.
- Markdown reports: per-finding verdict tag, a **Human review results** section with attribution and assessments, and the honest closing line that unverified output is never "confirmed".
- HTML reports: verdict badges on findings, the same review section, "No findings" now states this **does not mean the project is secure**.
- PDF reports: verdict tags per finding, human-review block (markdown stripped), and the same honest copy.
- 6 new tests (`TestReportsShowProvenance`); suite 371 → **376**.

### Documentation

- `docs/DEVELOPMENT_STATUS.md` (resumable requirement register), `docs/TESTING.md`, `docs/ARCHITECTURE.md`, `docs/DEPLOYMENT.md`, `docs/KNOWN_LIMITATIONS.md`, this file.

### 16-change UI feedback round (same release, PR #25)

- Landing copy revisions: heading "Verified scanner capabilities.", registry description, four-step description ("Four steps running live on the server…", retention clause matched to the FAQ's "metadata and findings" wording), FAQ intro, pricing intro (activation path), Enterprise callout ("Contact sales to get started"), em dash → comma in the detection band, pricing CTA → "View API pricing and plans".
- Engine explanation adopts "predictable, zero-hallucination report" phrasing; the AI-own-key/unverified and human-review-layer sentences are retained.
- Stats band's decorative "04" index removed (duplicated the Report step number; renumbering would break the 01–03 sequence).
- Hero secondary CTA: translucent white fill (rgba(255,255,255,0.08)) + crisper 1px light border.

## [2.2.0] — 2026-12-24 (merged as PR #21, deployed)

- BYOK: user-owned AI provider integration — provider registry (OpenAI-compatible: openai, openrouter, groq, mistral, together, custom), Fernet-encrypted key storage with fail-closed 503, Test Connection with 6 honest statuses, AI review labelled "AI suggestion / unverified", Developer + Support AI-config dashboards, ticket category `api_configuration`.
- Security: server-side RBAC `ai.config.own`, `ai.diagnostics.read`, `tickets.ai_support`, `tickets.assign`; keys never returned in full, never logged, never in frontend storage; SSRF-safe custom base URL validation.
- 41 dedicated tests; suite 295 → 336.

## [2.1.x] — 2026-12-23 (PRs #17–#20, deployed)

- Super Admin role, 17-permission RBAC matrix, Super Admin console, admin-day-operations subset, production upgrade path tests.
