# Database Design — AegisReview AI

**Status:** implemented, migrated and parity-verified (2026-12-25)
**Source of truth:** the SQLAlchemy models in `aegis/db.py`; the versioned SQL
migrations in `supabase/migrations/` produce exactly the same schema (verified
to zero drift by `scripts/schema_manifest.py` + catalog diffing).

Design principle, verbatim from the brief: **"Build the database around the
real product workflows, not around an arbitrary number of tables."** Every
table below exists because a shipped feature reads or writes it; every
candidate table that was *not* built has a documented consolidation reason.

---

## 1. Architecture layers

| Layer | Technology | Responsibility |
|---|---|---|
| Application | FastAPI + SQLAlchemy 2.0 (`aegis/db.py`) | All business logic, validation, authorization (server-side RBAC from `users.role`) |
| Schema management | `init_db()` (`create_all` + additive `_ensure_schema`) for local/dev SQLite; versioned SQL in `supabase/migrations/` for the managed PostgreSQL | Identical resulting schema on both engines |
| Database | SQLite (local default) / PostgreSQL 17 (managed Supabase project) | Storage, referential integrity, enum domains, CHECK constraints, RLS |
| Object storage | Supabase Storage (4 private buckets) | Future home of any at-rest blobs; currently dormant (see `STORAGE_ARCHITECTURE.md`) |

Both engines speak the same DDL through the models. The SQL migrations are
hand-maintained to mirror `create_all` output exactly, and
`scripts/schema_manifest.py` (plus `tests/test_database.py::test_models_and_manifest_agree`)
guarantees the two never drift apart again.

## 2. Module-by-module decisions (including what was deliberately NOT built)

### Authentication & profiles
- **`users`** — the single identity table. §17 profile fields are columns, not
  a separate `profiles` table: they are 1:1, always joined, and the wizard
  writes them in one `PATCH /api/auth/onboarding` — a second table would add a
  join for zero flexibility. Sensitive fields: `hashed_password` (bcrypt),
  `session_epoch` (global logout), `onboarding_completed` (drives the
  first-time wizard), `email_verified`.
- **`user_identities`** — linked OAuth accounts. `(provider, provider_sub)`
  UNIQUE guarantees one social identity maps to at most one local account
  (§16-E: no duplicates, secure linking).
- **`developer_requests`** — §17-C: selecting "Developer" at signup NEVER
  grants the role. One application row per user (UNIQUE `user_id`), lifecycle
  `pending → approved | rejected | info_required` with resubmission; only a
  Super Admin transitions it. `reviewed_by_id` is `ON DELETE SET NULL`.
- *Not built:* `account_preferences` — there are no preference settings that
  differ from profile columns today; a table with zero writers would be
  decorative. Revisit if user-level toggles ship.
- *Not built:* `developer_approvals` as a separate table — the approval is the
  transition of `developer_requests` (status, note, reviewer, timestamp); a
  second table would duplicate that state.

### Roles & permissions
- **`users.role`** — the only role store. Native PG enum `userrole`
  (`SUPER_ADMIN`, `ADMIN`, `DEVELOPER`, `SUPPORT`, `USER`).
- **`role_permissions`** — an *inspectable mirror* of the authoritative matrix
  in code (`ROLE_PERMISSIONS`), generated from code, refreshed by migration
  06. The application never consults it for decisions (`aegis/security.py`
  derives permissions server-side from the user's DB role). This keeps the
  matrix diffable in SQL without creating a second enforcement path.
- *Not built:* `user_roles` (M:N) — a user holds exactly one role; the §16/§17
  model defines single-role accounts and the Super Admin as the only grantor.
- *Not built:* `permission_audit_records` table — role/permission changes are
  admin actions and are already written to `system_logs` (actor, action,
  details, IP). One audit stream instead of two.
- **`admins` (legacy, left in place)** — created by an earlier hand-built
  round, not part of the app. Kept (production-safety rule: never drop
  existing tables without explicit authorization), RLS-walled, excluded from
  parity. Recommended for retirement once the production database is switched.

### Project management
- **`projects`** — owner (`ON DELETE CASCADE`), optional `assigned_to_id`
  developer (admin-managed assignment, `ON DELETE SET NULL`), `(owner_id,
  slug)` UNIQUE for stable URLs per owner.
- **`project_files`** — upload *metadata* only (name, type, language, size,
  upload_type, analysis_status). The payload itself is analysed transiently
  and discarded — never a DB blob, never object storage (privacy by design).
- *Not built:* `project_members` / `project_assignments` — the product has a
  single-owner + single-assigned-developer workflow; M:N membership tables
  would have no writer. The assignment lives on `projects.assigned_to_id` and
  developer access is derived from it.
- *Not built:* a separate file-metadata-per-project store duplicating
  `project_files` — `project_files` already carries both `scan_id` and
  `project_id`.

### Security scanning
- **`scans`** — one analysis run; denormalized severity counters
  (`n_critical…n_info`, `score`, `grade`, `verdict`) make list views index-only
  reads instead of aggregating findings.
- **`scan_jobs`** — background queue state. The **DB row is the source of
  truth** (§16-D: Redis only holds the transient queue entry and per-job
  locks); heartbeat + attempts + max_attempts support requeue-on-stale and a
  dead-letter state.
- **`findings`** — one detected issue; `fingerprint` carries triage state
  across rescans; `verification_state` is the provenance enum that keeps
  automated/AI/human verdicts strictly separated (a finding can only reach
  `human_verified` / `human_false_positive` through an assigned review).
- *Not built:* `scan_logs` — scan progress/errors live on `scans.error` and
  `scan_jobs.error`; there is no per-log-line feature.
- *Not built:* `scan_history` — `scans` **is** the history (append-only rows
  per run, ordered, indexed by `created_at`).
- *Not built:* `finding_evidence` as a separate table — evidence arrays are
  stored as `evidence_json` (parsed via typed properties on the model). At
  current scale a child table costs more than it buys; see §8 for the JSONB
  upgrade path.
- *Not built:* `finding_remediation` — remediation content lives on the
  finding (`fix_hint`, `fix_example`) and the human loop adds
  `finding_verifications.recommendation`; the workflow states
  (`fix_suggested → fix_submitted → verification_in_progress → resolved /
  reopened`) live on `review_requests.status` with server-enforced
  transitions.

### AI integration (BYOK)
- **`user_ai_provider_configs`** — one row per user. `encrypted_api_key`
  holds a Fernet token; plaintext keys are never stored and writes fail closed
  without the encryption secret. `key_tail`/`key_mask`/`key_fingerprint`
  support display and dedup without exposing material.
- **`ai_connection_tests`** — sanitized troubleshooting history (no key
  material, no raw provider responses) — this is the row staff may read.
- **`ai_recommendations`** — AI output per scan with `source ∈ (ai, rule)` so
  a model suggestion is never presented as a confirmed vulnerability;
  `verified` flips only through the human review loop.
- *Not built:* platform-level `ai_provider_configs` / `ai_model_configs` —
  AegisReview is BYOK by policy (§16/§17: the platform never spends an
  owner-owned key on a user's behalf; the deprecated single platform key is
  read-only for honest status reporting).
- *Not built:* `ai_review_sessions` / `ai_usage_logs` — a review is a scan
  operation: its output is `ai_recommendations`, its diagnostics are
  `ai_connection_tests`, and cost belongs to the user's own provider account.
  Rate limiting (hourly caps) is enforced in the app; it does not need a
  ledger table to be honest.

### Developer collaboration
- **`review_requests`** — the Layer-C human verification loop with the full
  11-state lifecycle and server-enforced transitions.
- **`finding_verifications`** — one verdict per finding per review (UNIQUE
  `(review_request_id, finding_id)` → idempotent re-review).
- **`review_messages`** — conversation on a request; `is_internal` notes are
  staff-only.
- **`project_messages`** — project-scoped user ↔ assigned-developer chat;
  `read_at` stamped when a non-author fetches the thread (no read-receipt
  bookkeeping table needed).
- *Not built:* generic `conversations` / `conversation_participants` /
  `messages` — the product has exactly **two** conversation kinds with
  different authorization rules (project-scoped: owner + assigned developer +
  admins; review-scoped: requester + assigned developer + staff). Two typed
  tables encode those rules in the schema; a generic table would push them
  into app code with nothing gained.
- *Not built:* `review_tasks` / `task_comments` — `review_requests` +
  `review_messages` are those things with correct FKs and cascades.

### Support
- **`support_tickets`** — `creator_id` (CASCADE), `assigned_to_id` /
  `developer_id` (SET NULL), category routing incl. the AI-configuration
  categories, sanitized `error_category` (never key material).
- **`ticket_messages`** — the full user ↔ support ↔ developer thread;
  `is_internal` notes hidden from the creator.
- *Not built:* `support_assignments` — assignment is a column pair on the
  ticket with FKs; a table would duplicate it. §16 support permission
  restrictions (assigned tickets only, sanitized diagnostics, no source code)
  are enforced server-side and documented in `RLS_SECURITY.md` §3.

### Reports & notifications
- **`reports`** — generation history (format + scan + user); downloads reuse
  the export pipeline, so no blob column and no bucket today.
- **`system_notifications`** — per-user bell feed (CASCADE on user and scan).
- *Not built:* `notification_preferences` — the product has no per-channel
  toggles yet; the table would have zero writers.

### Administration & auditing
- **`system_logs`** — the audit trail (actor SET NULL preserved, action,
  details, IP). Everything administrative (role changes, user deletions,
  setting changes, deletions of projects/scans) writes here in the same
  transaction as the mutation.
- **`platform_settings`** — key/value toggles (`registration_allowed`,
  `ai_enabled`, `maintenance_mode`).
- *Not built:* `security_events` as a separate stream — auth-related events
  (login failures, resets, epoch bumps, role grants) already log to
  `system_logs` with distinct action names; two streams would split one
  investigation timeline into two places.

### API product
- **`api_keys`** — SHA-256 hashed customer keys for `/api/v1`; prefix stored
  for lookup, plaintext never persisted.
- **`api_request_log`** — one row per authenticated product call (usage
  metering; `scan_id` intentionally *not* an FK so log rows outlive scans).

### Reference data
- **`supported_languages`** — admin-managed mirror of the engine registry,
  seeded idempotently at boot (`seed_supported_languages`).

## 3. UUIDs and key types

Primary keys are **32-char lowercase hex UUIDs** (`uuid4().hex`, `String(32)`)
generated client-side by `new_id()`. Rationale: id generators that never leak
row counts, safe across engines (SQLite has no native UUID type; PG text keys
index fine at this scale), and URL-safe. Every FK column is the same
`VARCHAR(32)` (SQLAlchemy 2.0 type propagation), so keys are uniform
everywhere.

## 4. Timestamps

- All business tables use `TIMESTAMPTZ` with `server_default=now()` where the
  model declares it (`users.created_at`, `developer_requests.*`,
  `finding_verifications.*`, `review_requests.*`, `user_identities.created_at`,
  `scans.created_at`, `oauth_codes` n/a).
- Client-side defaults (`default=utcnow`) are used where the model does so;
  the parity checker documents the two live supersets (`users.role`,
  `users.is_active`, `platform_settings.value/updated_at`) explicitly.
- `scan_jobs` intentionally uses naive `TIMESTAMP` columns (matching the
  model; jobs reconcile by heartbeat age, not wall-clock display).

## 5. `updated_at` triggers

Five tables have mutable rows whose freshness matters
(`developer_requests`, `review_requests`, `finding_verifications`,
`support_tickets`, `user_ai_provider_configs`). The ORM already maintains
`updated_at` (`onupdate=func.now()`); migration 01 adds the
`aegis_touch_updated_at()` trigger as defense-in-depth so direct SQL updates
(admin corrections, manual repairs) can never leave a stale `updated_at`.

## 6. JSONB policy

JSONB is used **only** where the structure is genuinely open-ended:
- `findings.tags_json / references_json / evidence_json` — engine-defined
  arrays of variable shape, parsed via typed properties on the model.
- `scan_jobs.payload` — per-job options blob.
No table stores "everything" in one JSON column: scalar columns are typed
(`NOT NULL` where required, FK-enforced, CHECK-enums on closed domains). The
`*_json` TEXT columns are the one deliberate deviation from strict JSONB —
they must stay TEXT to keep SQLite byte-compatible with PostgreSQL; the PG
migration path (§8) is documented.

## 7. Constraint summary (enforced in the migrated schema)

| Kind | Count | Examples |
|---|---|---|
| PKs | 28 | every table, `VARCHAR(32)` / natural key for settings |
| FKs | 47 | all with explicit `ON DELETE CASCADE` / `SET NULL` semantics (zero bare `NO ACTION` on user-facing delete paths) |
| UNIQUE | 10 | `users.email`; `user_identities (provider, provider_sub)`; `projects (owner_id, slug)`; `password_reset_tokens.token_hash`; `oauth_codes.code`; `finding_verifications (review_request_id, finding_id)`; `developer_requests.user_id`; `supported_languages.name`; `api_keys.key_hash`; `user_ai_provider_configs.user_id` |
| CHECK | 8 | `findings.severity` (5 engine severities), `findings.status`, `findings.verification_state` (6 provenance states), `finding_verifications.verdict`, `ai_recommendations.source/severity`, `support_tickets.category` |
| Enum types | 3 | `userrole`, `scanstatus`, `ticketstatus` (native PG enums; value domains also pinned by tests on SQLite) |
| NOT NULL | 176 columns | required identifiers, bodies, counters |
| Indexes | 66 | every query path the app exercises (see `DATABASE_AUDIT.md` F9) |

## 8. Performance & scaling notes

- **Denormalized counters on `scans`** keep list pages off findings
  aggregation; `findings(scan_id)` + `findings(severity)` indexes serve the
  drill-down.
- **Composite-candidate indexes** (documented, not created — kept at exact
  model parity): `findings (scan_id, severity)` if per-scan filtering grows;
  `system_logs (created_at DESC)` for the admin feed if log volume grows.
- **JSONB upgrade path**: when PostgreSQL-only, `ALTER TABLE findings ALTER
  COLUMN evidence_json TYPE jsonb USING evidence_json::jsonb` + GIN index —
  blocked today only by SQLite compatibility, which is a product requirement
  (zero-config local dev).
- **Connection management**: single engine, `pool_pre_ping`, pooled
  connection string from the Vercel↔Supabase integration; serverless-safe
  idempotent bootstrap with race retries.
- **N+1**: none on admin/list paths (explicit joins/aggregates);
  `Project.scans` is intentionally ordered+lazy and bounded by per-project
  scan counts.

## 9. Retention & safe deletion

| Data | Policy |
|---|---|
| `scan_jobs` dead letters | cleaned after `JOB_RETENTION_DAYS` (default 7) by the worker |
| Uploaded payloads | never at rest — transient analysis directory, discarded post-scan |
| `oauth_codes`, `password_reset_tokens` | single-use + short expiry; stale rows are harmless but a scheduled sweep (`DELETE … WHERE expires_at < now()`) is safe and recommended weekly |
| `api_request_log` / `system_logs` | append-only audit streams; recommend monthly archive-then-trim past 90 days (operator decision, documented here first) |
| User deletion | ORM + DB cascades remove owned projects/scans/findings/tickets/keys/identities; attribution links (`reviewed_by`, `verified_by`, authors, actors) become NULL — history is preserved without orphaning |
| Deleting an account is admin-only, audit-logged, and refuses to delete the caller, admin-tier accounts (unless Super Admin) or the last admin |
