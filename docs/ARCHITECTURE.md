# ARCHITECTURE — AegisReview AI (working summary)

Deep dives live in the numbered docs (`docs/01-architecture.md`, `02-tech-stack.md`, `03-database.md`, `06-scanning-engine.md`); this page is the current-state map an engineer needs to resume work.

## Stack

FastAPI 0.168 + SQLAlchemy 2.0 + Pydantic v2 · vanilla-JS SPA (no framework, `aegis/static/js/{api,ui,app}.js`) · Postgres in production, SQLite in tests · deployed on Vercel (`api/index.py` entrypoint, GitHub→Vercel integration).

## Services (master-prompt component map → code)

| Logical component | Code |
|---|---|
| Authentication & Authorization | `aegis/security.py` (JWT access/refresh, `current_user`, `require_permission`, `admin_permission`) |
| Project Ingestion | upload/repo/snippet routes in `aegis/api/app.py`; safety in `aegis/repofetch.py` + archive guards (traversal, bomb, size caps) |
| Repository Analysis | `aegis/engine/` (`languages.py`, `deps.py`, `models.py`) |
| Project Intelligence & Context | **partial** — language/dependency/file inventory only (see KNOWN_LIMITATIONS #7) |
| Static Security Analysis | `aegis/engine/rules.py` (53 deterministic rules), `analyzer.py` (suppressions `# aegis:ignore ID`), `baselines.py` |
| AI Provider Adapter | `aegis/providers.py` (OpenAI-compatible registry, SSRF-safe `validate_base_url`, `test_connection`) |
| AI-Assisted Analysis | `aegis/ai.py` + `aegis/byok.py` — user-owned keys only, Fernet at rest (`aegis/crypto.py`), fail-closed 503 |
| Finding Management | `findings` table + triage endpoints; **v2.3.0 adds verification provenance** (`verification_state`, `verified_by_id`, `verified_at`) |
| **Human Review Workflow** | `aegis/reviews.py` + review routes: request → assign → under review → verdicts → complete; the ONLY path to `human_verified` is a Developer verdict on an assigned review |
| Support Ticket Service | `support_tickets`/`ticket_messages` + support/developer routes (incl. AI-config category) |
| Notifications | `system_notifications` + `notify()` helper (scan/ticket events; review events pending) |
| Report Generation | `aegis/engine/exporters.py` (HTML/MD/SARIF/JSON/PDF) |
| Audit Logging | `system_logs` + `log_action()` on privileged actions |

## Layer separation (product invariant)

- **Layer A** — deterministic rules: findings born `automated`.
- **Layer B** — AI on the user's own key: always labelled `ai_suggested` / "unverified"; never persisted as confirmed.
- **Layer C** — human verification: only `review_service.record_verdict`, only by the assigned Developer, always attributed. Completion reverts unjudged findings to `automated` so the platform never implies a human checked what nobody checked.

## Key invariants

1. Every authorization decision is server-side from `ROLE_PERMISSIONS`; the browser never asserts role.
2. No endpoint returns a user's raw AI key; admin surfaces see sanitized diagnostics only.
3. Ownership is checked per-scan/per-project/per-review (`owned_scan`, `owned_project`, `review_service.may_view`); unassigned staff get 404s, not 403s, where existence itself should be hidden.
4. Migrations are additive (`_ensure_schema()`); never destructive without explicit authorization.

## Verified production state (2026-12-27, Iteration 1)

- Prod DB: Supabase project `koidvejsmviqocbkclgr` via pooler (owner-
  confirmed); `/api/health` exposes `database_host_domain` + `schema_probe`.
- Schema drift is self-healing: `_reconcile_columns()` (additive, idempotent,
  race-safe) runs in `init_db()` on every cold start.
- Asset freshness: all served HTML cache-busts `/static/*` refs with
  `?v=<commit-sha>` (runtime for function-served pages, build-time for the
  static copies in `public/`) — closes the stale-bundle window.
- Security headers on every response: nosniff, SAMEORIGIN,
  strict-origin-when-cross-origin, HSTS (CSP pending — backlog B-1).
- Deploy verification protocol: never trust READY — check public-domain
  health fields + run `prod-smoke.yml` (evidence commits to the branch).
- Operations workflows committed: `diagnose-vercel.yml` (read-only mapping),
  `repair-domain.yml` (domain re-bind + SSO fallback), `prod-smoke.yml`.

## Developer approval & granular permissions (2026-12-27)

Developer onboarding is a two-step, Super-Admin-gated flow on top of the
existing RBAC (`aegis/db.py` `ROLE_PERMISSIONS` remains the source of truth):

- **Registration** (`role=developer`) creates a plain USER account plus a
  `pending` `developer_requests` row; applicants may optionally list
  `requested_permissions` (validated server-side against the 10-permission
  developer catalog). No developer access exists until approval — frontend
  values are never trusted for role/status.
- **Lifecycle:** `pending → approved | rejected | info_required`,
  `approved ↔ suspended`, `approved|suspended → revoked` (role returns to
  USER; re-application revives the same row). Every transition is recorded
  in `developer_approval_events` (actor, reason, details), logged via
  `log_action`, and notified to the applicant (`SystemNotification`).
- **Granular permissions:** `user_permissions` override rows (unique per
  user+permission) express grant/revoke deltas on the DEVELOPER role
  defaults. `effective_permissions()` computes the live set (suspended →
  plain USER set; Super Admin → all). `has_permission(..., db)` is
  db-aware, so HTTP dependencies enforce the effective set server-side.
  Approval with no selection = full role defaults; unknown permissions
  → 422. Self-review is always denied (even for a Super Admin); the
  management endpoints are Super-Admin-only.
- **Enforcement points:** verdict recording requires an active
  `reviews.perform`; suspended developers are excluded from review/ticket
  assignment lists and assignment endpoints; the developer workspace shows
  PENDING / APPROVED (+ active permissions) / REJECTED+SUSPENDED+REVOKED
  (with the admin's reason) states.
- **Admin surfaces:** SPA "Developer Management" tab (`app.js`) and the
  standalone `/admin` panel tab (`admin.html`): totals (total / pending /
  approved / rejected / suspended), request table (name, email,
  registration date, profile, requested role, status, requested
  permissions, actions), detail view with history + permission matrix,
  confirmations before consequential actions.
- **DB:** migration `20261227085423_aegis_developer_permissions_review`
  (applied to production, RLS enabled on both new tables, deny-by-default
  for REST roles; additive only).
