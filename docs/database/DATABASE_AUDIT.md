# Database Audit — AegisReview AI

**Audited:** 2026-12-25 · **Auditor role:** Database Architect / PostgreSQL Specialist
**Supabase project:** `ikmopfgsmifnsycpbtfe` (region `eu-west-1`, PostgreSQL 17.12)
**Code baseline:** §17 (`bfa9476`, v2.6.0)

> Every claim below is backed by a query result, a code reference, or a live
> endpoint response captured during this audit. Commands and probes are listed
> in `DATABASE_TEST_REPORT.md`.

---

## 0. Executive answer to the triggering question

> *"Why are there only four tables in the Supabase Table Editor — is the
> database actually complete?"*

**The four visible tables (`admins`, `platform_settings`, `role_permissions`,
`users`) are hand-built mirrors, not the application's database. The
application's production database is a different PostgreSQL, and the Supabase
project was never wired to it.** The deployed app has 28 fully-modeled,
fully-persisted tables (SQLAlchemy, `aegis/db.py`) — none of which existed in
this Supabase project before this audit round. Since this round, the Supabase
project carries the **complete, parity-verified schema** of all 28 application
tables with RLS enabled everywhere — ready to be pointed at.

---

## 1. What the audit inspected

| Surface | Method | Evidence |
|---|---|---|
| Supabase schemas | `pg_namespace` catalog query | 10 schemas: `auth`, `extensions`, `graphql`, `graphql_public`, `information_schema`, `public`, `realtime`, `storage`, `supabase_migrations`, `vault` — no custom schema exists |
| Supabase `public` tables | `pg_class` + `information_schema.columns` | Exactly 4 tables before this round: `admins`, `platform_settings`, `role_permissions`, `users` |
| Supabase migration history | `supabase_migrations.schema_migrations` | Only 2 migrations, both dated 2026-12-23 (see §3) |
| RLS state | `pg_class.relrowsecurity` + `pg_policies` | RLS enabled on the 4 tables; 4 policies total (all for Supabase Auth REST roles) |
| Functions / triggers | `pg_proc` / `pg_trigger` | One `SECURITY DEFINER` function `aegis_is_admin()`; **no triggers, no `updated_at` automation** |
| Indexes | `pg_indexes` | Only the hand-created RBAC trio |
| Authentication integration | `auth.users` catalog count | **0 Supabase-Auth users** — the app does not use Supabase Auth |
| Storage | `storage.buckets` | **0 buckets** existed |
| Live row data | counts + `pg_stat_user_tables` | `users` 1 row (SUPER_ADMIN), `admins` 1 row, `role_permissions` 40 rows (hand-seeded, outdated), `platform_settings` 3 rows |
| Application models | `aegis/db.py` | 28 SQLAlchemy models (see §5) |
| Application queries | `aegis/api/app.py` (4168 lines), `aegis/jobs.py`, `aegis/worker.py` | All feature reads/writes go through the SQLAlchemy models; no raw SQL; no mock data paths |
| Frontend queries | `aegis/static/js/api.js`, `index.html` | The browser talks **only** to the FastAPI backend (`/api/*`). Zero direct database/Supabase calls from frontend code |
| Production deployment | live `GET /api/health` | `database_engine: postgresql`, `admin_exists: true`, `super_admin_exists: false` |

## 2. Why only four tables are visible — the evidence chain

1. **The app's schema is created by the app, wherever it connects.** On every
   serverless cold start `bootstrap()` runs `init_db()` at import time
   (`aegis/api/app.py:173` → `db.py:1242`): `Base.metadata.create_all()` +
   additive `_ensure_schema()`. A successful boot against any PostgreSQL
   therefore leaves **all 28 tables** behind.
2. **The deployed app boots successfully** — `GET /api/health` returns
   `status: ok, database_engine: postgresql` (verified live during this audit).
3. **This Supabase project does not contain the 28 tables** — catalog query
   before this round: 4 tables only.
4. **Therefore the deployed app's `DATABASE_URL`/`POSTGRES_URL` resolves to a
   different PostgreSQL than this Supabase project.** This is *confirmed* by
   the health payload's role counters: production reports
   `admin_exists: true, super_admin_exists: false`, while this project's
   `users` table holds exactly **one** account with role `SUPER_ADMIN` and
   **no** `ADMIN`. A shared database would report the same rows twice; it
   cannot report opposite ones.
5. **The four tables were hand-built, not app-created:**
   - `supabase_migrations.schema_migrations` contains exactly two hand-written
     migrations from **2026-12-23 19:05** (`rbac_role_permissions_and_super_admin`,
     `rls_policies_users_rbac`) that create `role_permissions` +
     `platform_settings` and their RLS policies. Their stored SQL says so
     explicitly: *"mirroring the application's RolePermission / PlatformSetting
     models"*.
   - `users` (2026-12-23 15:34) and `admins` (2026-12-23 18:29) were created
     **outside the migration system** (no migration statement creates them).
     `pg_stat_user_tables` shows 2 inserts / 2 updates / **1 delete** on
     `users` — manual session activity, not an app bootstrap.
   - `role_permissions.id` in the hand migration is derived as
     `substr(md5(role || ':' || perm), 1, 32)`; the application's
     `RolePermission.id` is `uuid4().hex` (a different generator) — the table
     predates any app connection by construction.
6. **Where production actually points could not be read.** The Vercel API
   token available to this session is scope-limited: `list_projects` /
   `list_env_vars` return *"Access denied — limited token"*. Repo docs
   (`docs/03-database.md`, `docs/07-deployment.md`) *claim* this project ref,
   but that claim is disproven by items 2–4 above. The connection decision and
   the safe switch runbook are in `DATABASE_MIGRATIONS.md` §4.

## 3. Findings (each with evidence)

### F1 — The Supabase project was never the application database *(High)*
Full chain in §2. Consequence: everything the user saw in the Table Editor was
a static RBAC diorama; no feature ever read or wrote it.

### F2 — No feature is connected to this Supabase project; none is mocked either *(Informational)*
Code review of every write path (`aegis/api/app.py`, `auth_email.py`,
`oauth.py`, `jobs.py`, `worker.py`) shows all 28 models are genuinely
persisted (registration, developer applications, projects, scans, findings,
reviews, tickets, notifications, audit logs, BYOK AI configs, API keys, job
queue). The only demo data is `SEED_DEMO` (default **false**, opt-in for local
evaluation — `config.py`), and the password-reset flow answers honestly when
SMTP is unconfigured rather than faking a send. **No mock data or fake success
responses exist in production code paths.**

### F3 — The hand-built mirror schema was incomplete and wrong *(High — fixed this round)*
- `users` lacked **13 columns** the app requires (all §16/§17 profile +
  session fields: `display_name`, `organization`, `country`, `profession`,
  `avatar`, `headline`, `skills`, `expertise`, `experience_level`,
  `portfolio_url`, `linkedin_url`, `onboarding_completed`, `session_epoch`)
  — the app could not even represent its own users on this schema.
- `role_permissions` held a **40-row hand-transcribed matrix**; the canonical
  matrix in code is **66 rows** (24 permissions × roles; the hand copy
  predated the BYOK/`ai.*` and `reviews.*` permissions).
- `role_permissions.id` used a different id-generation scheme than the app.
- The `admins` table is **not part of the application at all** (the app stores
  roles on `users.role`; §16 consolidated all admin tiers into `users.role`).
- 24 of 28 application tables did not exist.
- **No triggers** (`updated_at` was only maintained by the ORM).
- **No CHECK constraints**, no storage buckets.

### F4 — RLS existed only on 4 tables, and was decorative *(High — fixed this round)*
The 4 policies (`users_select_own` via JWT email, three admin-tier reads)
target Supabase Auth JWTs, which this app never issues (`auth.users` is
empty). 24 tables had no RLS at all. Posture fixed this round: **RLS enabled
on all 28 tables + the legacy `admins` table, deny-by-default for
`anon`/`authenticated`** — verified live with probes 8–10
(`42501 permission denied`). Full analysis in `RLS_SECURITY.md`.

### F5 — FK delete-path gaps in the application schema *(High — fixed this round)*
Five foreign keys lacked DB-level `ON DELETE` actions while the ORM had no
relationship to cascade them, so legitimate deletions would fail with
`IntegrityError` on **both** SQLite and PostgreSQL:

| Gap | Trigger | Fix |
|---|---|---|
| `developer_requests.reviewed_by_id` | Admin deletes a user who reviewed a developer application | `ON DELETE SET NULL` (model + migration) |
| `password_reset_tokens.user_id` | Admin deletes a user with outstanding reset links | `ON DELETE CASCADE` |
| `scan_jobs.scan_id` | Scan deleted while a queued job references it | `ON DELETE SET NULL` |
| `scan_jobs.project_id` | Project deleted while a queued job references it | `ON DELETE SET NULL` |
| `user_identities.user_id`, `developer_requests.user_id`, `oauth_codes.user_id` | Raw-SQL deletion of a user | `ON DELETE CASCADE` (mirrors ORM cascades) |

Each fix is regression-tested (`tests/test_database.py::test_reviewer_removal_does_not_orphan_developer_request`,
`test_deleting_user_drops_outstanding_reset_tokens`, `test_scan_delete_nulls_job_reference`,
`test_project_delete_cascades_scans_and_keeps_unlinked_job`) and verified live
(probe 7: deleting a developer NULLs `projects.assigned_to_id` **and**
`developer_requests.reviewed_by_id` while keeping the rows).

### F6 — Documentation claimed a database that isn't the database *(Medium — fixed this round)*
`docs/03-database.md` claimed "12 tables" (actual: 28) and named this Supabase
project as production's store (disproven, §2). Both documents are rewritten in
this round.

### F7 — Storage: no buckets, no blobs — by design, now formalized *(Informational)*
Uploads are analysed in a transient directory and **never persisted** (neither
DB blobs nor object storage) — a deliberate privacy decision recorded on
`ProjectFile` ("only metadata is retained"). §17 avatars are size-capped inline
data-URLs. Four **private** buckets (`project-uploads`, `security-reports`,
`chat-attachments`, `profile-avatars`) now exist with owner-scoped policies for
future adoption. Analysis + adoption runbook in `STORAGE_ARCHITECTURE.md`.

### F8 — No plaintext secrets anywhere in the schema *(Verified — pass)*
- `users.hashed_password` — bcrypt hash only.
- `user_ai_provider_configs.encrypted_api_key` — Fernet token; plaintext keys
  are never stored (writes fail closed when the encryption secret is unset —
  `aegis/crypto.py`); no endpoint returns key material; staff see sanitized
  `ai_connection_tests` rows only.
- `api_keys.key_hash` — SHA-256 of the secret; plaintext shown once at
  creation and never retrievable.
- `password_reset_tokens.token_hash` — SHA-256; the JWT itself is never
  stored.
- The Supabase service-role key appears in no frontend file (grep across
  `aegis/static/**` finds no `supabase` reference at all).

### F9 — Performance posture *(Medium — mostly resolved)*
- **Index coverage is complete for the app's access patterns** — 66 indexes
  across 28 tables (every FK that the models declare indexed, plus the admin
  listing indexes the app itself creates via `_ensure_indexes`). Verified
  against the live catalog.
- **N+1 hotspots** were reviewed: the admin dashboards use explicit joins or
  subquery aggregates (`admin_list_projects` joins users + count subquery);
  `Project.scans` relationship is ordered and loaded per-project (bounded by
  scan counts). `Finding.evidence` lives in JSONB-ready `*_json` TEXT columns
  and is parsed in Python — acceptable at current scale; flagged as a future
  JSONB migration candidate in `DATABASE_DESIGN.md` §8.
- **Connection management**: engine uses `pool_pre_ping`; the Supabase
  integration URL is a pooled connection; serverless cold starts run
  idempotent DDL with retry-on-race (3 attempts, `ProgrammingError` only).
- **Pagination**: list endpoints bound with `.limit()` (50–200); findings
  endpoints paginate by scan.
- **Transactions**: multi-table operations (user deletion, review completion)
  run in a single session/transaction; job state transitions are guarded by
  heartbeat + attempt columns with reconcile-on-boot (DB, never Redis, is the
  source of truth — §16-D).
- **Retention**: `JOB_RETENTION_DAYS` cleans dead jobs; audit/log tables grow
  monotonically — retention guidance in `DATABASE_DESIGN.md` §9.

## 4. State before → state after this round

| Aspect | Before audit | After audit (verified) |
|---|---|---|
| `public` tables | 4 (hand-built partial mirror) | **28 app tables + legacy `admins`** |
| Model↔DB parity | none (24 tables missing, 13 user columns missing) | **exact** — 284 columns, 47 FKs, 10 uniques, 66 indexes diff-verified to zero drift |
| RLS | 4 tables, dormant policies | **all 28 + admins enabled, deny-by-default** (probes 8–10) |
| Triggers | 0 | `updated_at` triggers on 5 mutable tables |
| CHECK constraints | 0 | 8 (severity/status/verification/verdict/source/category domains) |
| Storage | 0 buckets | 4 private buckets + 4 owner-scoped policies |
| RBAC seed | 40 stale rows | 66 canonical rows (generated from code) |
| Migrations | 2 hand-written | **12** (2 legacy + 10 versioned, ordered, applied, recorded) |
| Delete-path FK bugs | 5 | 0 (model + DB + tests) |
| Prod wiring | undocumented & wrong in docs | runbook + corrected docs (connection change is an operator step, see §6) |

## 5. The application's 28 persistent entities (all connected)

**Identity & access (6):** `users` (single role store — SUPER_ADMIN/ADMIN/
DEVELOPER/SUPPORT/USER), `user_identities` (OAuth links, unique per provider
identity), `developer_requests` (§17 approval workflow — the role is never
self-granted), `password_reset_tokens` (single-use, hashed), `oauth_codes`
(single-use exchange), `session_epoch` column on `users` (logout-everywhere).

**RBAC & platform config (2):** `role_permissions` (inspectable mirror of the
code matrix — never consulted for authorization), `platform_settings`
(Super-Admin toggles). *No* separate `admins`, `user_roles`, or
`permission_audit` tables — the role lives on the user, permissions derive
from it, and admin actions are audited in `system_logs` (consolidation
rationale in `DATABASE_DESIGN.md` §2).

**Projects & scanning (7):** `projects`, `scans`, `findings`,
`project_files` (metadata only), `reports`, `project_health_scores`,
`scan_jobs` (queue state; DB is the source of truth — §16-D).

**Human review collaboration (4):** `review_requests`,
`finding_verifications` (unique verdict per finding per review),
`review_messages` (with staff-only `is_internal`), `project_messages`
(project-scoped chat with read receipts).

**Support (2):** `support_tickets` (category-routed, developer escalation),
`ticket_messages` (full thread; §16 support restrictions enforced app-side).

**Notifications & audit (2):** `system_notifications`, `system_logs`.

**API product (2):** `api_keys` (hashed), `api_request_log`.

**AI BYOK (3):** `user_ai_provider_configs` (Fernet-encrypted keys),
`ai_connection_tests` (sanitized diagnostics), `ai_recommendations`
(provenance-labelled `ai` vs `rule`).

## 6. What could NOT be verified in this round (honest limits)

1. **Which PostgreSQL production actually uses.** The Vercel connector token
   is scope-limited (`Access denied` on env reads) and the sandbox cannot open
   outbound connections to the database. The production database was therefore
   *fingerprinted* (engine + role counters) but not *identified*. The switch
   runbook in `DATABASE_MIGRATIONS.md` §4 covers both possible wirings and
   requires the owner's Vercel access; it preserves existing accounts by
   design (data export step before cutover).
2. **Live end-to-end traffic against the migrated Supabase schema.** The
   schema is parity-verified and behavior-probed (13 live probes), but the app
   has not yet served traffic against it — that happens at cutover, and the
   app's own bootstrap (`init_db`) is idempotent against the migrated schema
   by construction (verified: parity = exactly what `create_all` emits).
3. **Supabase Auth** is intentionally unused (the app has its own auth, §16-E);
   the dormant JWT-email policies are kept documented, not depended upon.
