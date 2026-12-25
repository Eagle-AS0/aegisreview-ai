# 03 — Database

> **Deep-dive docs:** the complete database work (audit, design rationale, ER
> diagram, RLS, storage, migrations, test report) lives in
> [`docs/database/`](database/) — start with
> [`database/DATABASE_AUDIT.md`](database/DATABASE_AUDIT.md) and
> [`database/ER_DIAGRAM.md`](database/ER_DIAGRAM.md). This page is the
> practical overview.

## What runs where

| Environment | Database | Connection |
|---|---|---|
| **Production (Vercel)** | **PostgreSQL** (`database_engine: postgresql` on `/api/health`) | `DATABASE_URL` env → `POSTGRES_URL` (Vercel↔Supabase integration) → sqlite fallback |
| **Supabase project** `ikmopfgsmifnsycpbtfe` (eu-west-1, PG 17) | PostgreSQL, **schema-complete & parity-verified** (28 tables + legacy `admins`, 47 FKs, RLS, 4 private buckets) | managed by versioned migrations in `supabase/migrations/` |
| **Local development** | SQLite file `aegis.db` (zero config) | automatic fallback when no URL is set |
| **Tests** | SQLite (per-test engine, `PRAGMA foreign_keys=ON`) | `tests/` fixtures |

**Honest note on production wiring:** the deployed Vercel app reports
`database_engine: postgresql`, but which PostgreSQL instance actually backs it
could not be verified from the repository (the Vercel API token available to
automation cannot read env vars, and the Supabase project's tables received no
application writes before 2026-12-25). The audit conclusion and the
operator runbook for pointing production at the (now parity-complete)
Supabase project are in
[`database/DATABASE_MIGRATIONS.md` §4](database/DATABASE_MIGRATIONS.md).

## Schema management — two coordinated paths, one schema

| Path | Mechanism |
|---|---|
| **Supabase (production target)** | Versioned SQL files in `supabase/migrations/` (10 applied migrations, 2026-12-25). See [`database/DATABASE_MIGRATIONS.md`](database/DATABASE_MIGRATIONS.md). |
| **Local dev / tests / cold start** | `init_db()` in `aegis/db.py`: `Base.metadata.create_all` + additive `_ensure_schema()` (`ALTER TABLE … ADD COLUMN`) + `_ensure_indexes()` + RBAC seed. Idempotent — safe on every boot. |

The guarantee that both paths produce the **same schema** is machine-checked:
`scripts/schema_manifest.py` renders the PostgreSQL DDL the models produce and
diffs it against the live catalog (verified **zero drift**: 284 columns, 47
FKs, 10 unique constraints, 66 indexes — see
[`database/DATABASE_TEST_REPORT.md` §4](database/DATABASE_TEST_REPORT.md)),
and `tests/test_database.py` keeps the manifest honest on every CI run.

## The 28 tables

Defined in `aegis/db.py` (models L196–1113). Grouped by module:

**Identity & RBAC** — `users` (role: native PG enum `userrole` —
`super_admin`/`admin`/`developer`/`support`/`user`; §17 profile columns;
`session_epoch` for logout-everywhere), `user_identities` (OAuth links),
`developer_requests` (Super-Admin-gated developer applications, one per
user), `password_reset_tokens` (hashed, single-use), `oauth_codes`,
`role_permissions` (66 canonical role↔permission rows), `platform_settings`,
`supported_languages`.

**Projects & scanning** — `projects` (owner + optional
`assigned_to_id` developer), `scans` (snippet/upload/repo; denormalized
`score`/`grade`/`n_*` counters), `findings` (engine rule hits with
`verification_state` + triage `fingerprint`), `project_files` (**metadata
only** — uploaded payloads are analysed in a transient directory and
discarded, never stored in the DB), `reports` (generation history:
html/md/json/sarif/pdf), `project_health_scores`, `scan_jobs` (queue state
for background workers).

**Human review (developer collaboration)** — `review_requests` (11-state
server-enforced lifecycle), `finding_verifications` (per-review verdicts,
unique per review+finding), `review_messages` (thread with
`is_internal` staff-only flag), `project_messages` (project-scoped
user ↔ assigned-developer chat, `sender_role`, `read_at`).

**Support & platform** — `support_tickets` (creator/assignee/routed
developer + `category`, sanitized `error_category` — never key material),
`ticket_messages` (thread, `is_internal`), `system_notifications`,
`system_logs` (audit trail: actor, action, details, ip),
`api_keys` (SHA-256 hash only, prefix + `revoked`), `api_request_log`.

**AI (BYOK)** — `user_ai_provider_configs` (**one per user**, Fernet-encrypted
key + `key_tail`/`key_fingerprint`; plaintext keys are never written),
`ai_connection_tests` (sanitized `error_category`, latency),
`ai_recommendations` (`source` = `ai`|`rule`, `verified`, `fix_example`).

```
users ──< user_identities / developer_requests / password_reset_tokens / oauth_codes
  │  ──< projects ──< scans ──< findings ──< finding_verifications >── review_requests
  │        │           │           └─< ai_recommendations                 │
  │        │           ├─< reports / project_files / health_scores        ├─< review_messages
  │        │           └─< scan_jobs                                     └─< finding_verifications
  │        ├─< project_messages
  │        └─< project_health_scores
  │  ──< support_tickets ──< ticket_messages
  │  ──< system_notifications / system_logs / api_keys ──< api_request_log
  │  ──< user_ai_provider_configs (1:1) / ai_connection_tests / ai_recommendations
  └─> role_permissions (66 rows: role → permission matrix)
```

The full diagram with every column, PK/FK, cardinality and `ON DELETE` action
is [`database/ER_DIAGRAM.md`](database/ER_DIAGRAM.md).

## Relationship conventions

- **Ownership = `ON DELETE CASCADE`.** Deleting a user removes their projects,
  scans, findings, reports, tickets, notifications and AI config in one
  statement; deleting a project/scan removes its tree (verified live — probe
  6 in [`database/DATABASE_TEST_REPORT.md`](database/DATABASE_TEST_REPORT.md)).
- **Attribution = `ON DELETE SET NULL`.** `projects.assigned_to_id`,
  `findings.verified_by_id`, `review_requests.assigned_developer_id`,
  message authors, `system_logs.actor_id` — history is preserved, the link is
  anonymized (probe 7).
- **Developer access is only ever granted via the three assignment links**
  (`projects.assigned_to_id`, `review_requests.assigned_developer_id`,
  `support_tickets.developer_id`), all admin-controlled — enforced
  server-side, with RLS deny-by-default as the DB-level wall
  ([`database/RLS_SECURITY.md`](database/RLS_SECURITY.md)).

## Constraints & enums

47 foreign keys · 10 unique constraints (incl. per-review verification and
one-AI-config-per-user) · 8 CHECK domains (finding severity/status/
verification_state, review status, ticket category, AI source/severity, …) ·
2 native PG enums (`userrole`, `scanstatus`) · 66 indexes. The full table is
[`database/DATABASE_DESIGN.md` §7](database/DATABASE_DESIGN.md); every value
domain matches what the application provably writes.

## Seed data

- `role_permissions` is seeded to the canonical **66 rows** from
  `ROLE_PERMISSIONS` in code (migration `aegis_rbac_seed_refresh` +
  `_seed_role_permissions()` on boot).
- `supported_languages` is seeded via `/api` bootstrap (admin-editable).
- `SEED_DEMO=true` creates `demo@aegis.dev` / `aegis-demo-2024` with a sample
  scan — **local evaluation only; the flag defaults to off and must never be
  set in production.**
- Admin/Super-Admin bootstrap accounts are created from `ADMIN_PASSWORD` /
  `SUPER_ADMIN_EMAIL` + `SUPER_ADMIN_PASSWORD` env vars on boot (see
  [07 — Deployment](07-deployment.md)).
