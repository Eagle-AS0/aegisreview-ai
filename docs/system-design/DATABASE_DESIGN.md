# Database Design — AegisReview AI

PostgreSQL in production (Supabase), SQLite in tests/dev. Schema is created by
SQLAlchemy models (`aegis/db.py`) plus **additive** migrations in
`_ensure_schema()` — columns/tables are only ever added, never dropped
without explicit authorization.

## 1. Entity relationships

```mermaid
erDiagram
    users ||--o{ projects : owns
    users ||--o{ scans : owns
    users ||--o{ projects : "assigned_to (developer)"
    users ||--o{ scan_jobs : submits
    users ||--o{ review_requests : requests
    users ||--o{ support_tickets : creates
    users ||--o{ api_keys : owns
    users ||--o{ ai_recommendations : runs
    users ||--o{ system_notifications : receives
    users ||--o{ user_identities : "OAuth links"
    users ||--o{ ai_provider_configs : "BYOK config"
    users ||--o{ findings_verifications : verifies
    projects ||--o{ scans : contains
    projects ||--o{ project_messages : "chat thread"
    scans ||--o{ findings : reports
    scans ||--o{ scan_jobs : "produced by"
    scans ||--o{ ai_recommendations : "AI suggestions"
    findings ||--o{ finding_verifications : "human verdicts"
    review_requests ||--o{ finding_verifications : contains
    review_requests ||--o{ review_messages : thread
    support_tickets ||--o{ ticket_messages : thread
    api_keys ||--o{ api_request_logs : metered
```

## 2. Core tables

| Table | Purpose | Key columns / constraints |
|---|---|---|
| `users` | accounts + roles | `email` (unique, lowercased logins), `role` ∈ user/developer/support/admin/super_admin, `hashed_password` bcrypt, `email_verified`, `is_active` |
| `user_identities` | OAuth account links | `(provider, provider_sub)` unique → prevents duplicate linking; FK → users ON DELETE CASCADE |
| `oauth_codes` | single-use sign-in exchange codes | `code`, `user_id`, `expires_at` (60 s), `used` |
| `projects` | workspaces | `owner_id` FK users, `assigned_to_id` FK users (the Developer), unique `slug` per owner |
| `scans` | scan results | `owner_id`, `project_id` (nullable), `source_kind` (snippet/file/zip/repo/api), score/grade/verdict, severity counters, `engine_version` |
| `findings` | one per rule hit | FK scan ON DELETE CASCADE, `rule_id` (AEGIS-*, `AEGIS-DEPS-*` for the dependency analyser), `fingerprint` (stable across rescans), `file`, `line`, `code`, severity/confidence, `status` (open/fixed/ignored/false_positive), `verification_state` (`automated`/`ai_suggested`/`pending_human_review`/`human_verified`), `verified_by_id` FK users, `verified_at` |
| `review_requests` | human verification loop | `scan_id`, `requester_id`, `assigned_developer_id`, `status` ∈ REVIEW_STATES (+fix-loop states), `REVIEW_TRANSITIONS` enforced server-side |
| `finding_verifications` | one verdict per (review, finding) | unique `(review_request_id, finding_id)`; `verdict`, `notes`, `verified_by_id`, `verified_at` |
| `review_messages` | review thread | `review_request_id`, `author_id`, `author_role`, `is_internal` (staff notes never returned to requester) |
| `project_messages` | project chat | FK project ON DELETE CASCADE, `sender_id` ON DELETE SET NULL, `sender_role`, `body ≤4000`, `read_at` (stamped on fetch by non-author) |
| `support_tickets` | support queue | `creator_id`, `status` ∈ open/responded/forwarded/closed, `assigned_to_id`, `category` (`api_configuration` for BYOK issues) |
| `ticket_messages` | ticket thread | FK ticket CASCADE, `author_id`, `author_role`, `is_internal` |
| `scan_jobs` | background queue record (source of truth) | `status` ∈ queued/running/completed/failed/dead, `owner_id`, `artifact_path` (cleared after completion), `attempts`/`max_attempts`, `error`, `scan_id`, `heartbeat_at`; indexed on `status`, `owner_id` |
| `ai_provider_configs` | BYOK configuration | `user_id` unique, provider/model/base_url, `encrypted_api_key` (Fernet), `status`, `last_error_category` — **never stores or returns raw keys** |
| `ai_recommendations` | AI suggestions | `scan_id`, `user_id`, `source="ai"`, `verified=False`, provider/model attribution |
| `api_keys` / `api_request_logs` | v1 customer API | `key_hash` (sha256), `key_prefix` (display only), per-request metering |
| `system_notifications` | in-app notifications | `user_id`, `is_read`, optional `scan_id` deep-link |
| `system_logs` | audit trail | `actor_id` (nullable for failed logins), `action`, `details`, `ip` — written by `log_action()` on every privileged action |

## 3. Indexes and access policy

* Hot paths indexed: `findings.scan_id`, `scans.owner_id`, `scan_jobs.status`,
  `scan_jobs.owner_id`, `project_messages.project_id`, FK columns throughout.
* **Access policy is application-layer, deliberately.** The app connects as a
  single service account, so Postgres RLS would be bypassed by construction;
  instead every query is scoped by ownership/assignment in `app.py`
  (`owned_scan`, `owned_project`, `review_service.may_view`, chat
  participants, job isolation) and enforced by RBAC dependencies. Supabase
  RLS protects any *direct* client access paths that may be added later; the
  service credential is server-only.
* Migrations are additive; the full test suite runs against the same model
  definitions, so a migration that breaks queries fails CI.
