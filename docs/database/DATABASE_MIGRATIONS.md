# Database Migrations — AegisReview AI

**Status:** 10 versioned migrations applied and recorded on the production
Supabase project (2026-12-25), in addition to the 2 pre-existing hand-written
ones from 2026-12-23. Schema verified to zero drift against the models.

---

## 1. Two coordinated migration paths, one schema

| Path | Mechanism | Used for |
|---|---|---|
| **Managed PostgreSQL (Supabase)** | Versioned SQL files in `supabase/migrations/`, applied through the Supabase migration workflow (dashboard "Migration" / CLI `supabase db push` / API). Applied migrations are recorded in `supabase_migrations.schema_migrations`. | Production |
| **Local development / tests (SQLite)** | `init_db()` → `Base.metadata.create_all()` + additive `_ensure_schema()` at boot (`aegis/db.py`) | `python run.py`, pytest, preview |

Both paths produce the **same schema**. The guarantee is machine-checked:
`scripts/schema_manifest.py` renders the exact PostgreSQL DDL the models
produce, and the catalog-diff queries (documented in §5) verify the live
database matches it — verified to **zero drift** on 2026-12-25 after the
repair migrations below. `tests/test_database.py::test_models_and_manifest_agree`
keeps the manifest honest on every CI run.

## 2. Migration inventory (in `supabase/migrations/`, applied in order)

| # | File | Contents |
|---|---|---|
| 01 | `20261223190519_rbac_role_permissions_and_super_admin.sql` | legacy (dashboard era, 2026-12-23): fresh-install prerequisites (`userrole` enum, `users`, `admins` — created before migrations existed, guarded + idempotent) + `role_permissions` (40-row seed) + `platform_settings` |
| 02 | `20261223190545_rls_policies_users_rbac.sql` | legacy (2026-12-23): `aegis_is_admin()` (SECURITY DEFINER), dormant JWT-email SELECT policies on `users`/`role_permissions`/`platform_settings`, REST-role privilege revokes |
| 03 | `20261225135122_aegis_core_identity.sql` | `userrole` enum guard, `aegis_touch_updated_at()` function, users repair (13 §16/§17 columns + `created_at NOT NULL` + role index), `user_identities`, `developer_requests`, `password_reset_tokens`, `oauth_codes` with FKs/uniques/indexes + updated_at trigger |
| 04 | `20261225135145_aegis_projects_and_scans.sql` | `scanstatus` enum; `projects`, `scans`, `findings` (+3 CHECK domains), `project_files`, `reports`, `project_health_scores`, `scan_jobs` |
| 05 | `20261225135158_aegis_collaboration.sql` | `review_requests`, `finding_verifications` (+verdict CHECK, per-review uniqueness), `review_messages`, `project_messages` + triggers |
| 06 | `20261225135226_aegis_support_and_platform.sql` | `ticketstatus` enum; `support_tickets` (+category CHECK, trigger), `ticket_messages`, `system_notifications`, `system_logs`, `supported_languages`, `api_keys`, `api_request_log` |
| 07 | `20261225135238_aegis_ai_byok.sql` | `user_ai_provider_configs` (trigger), `ai_connection_tests`, `ai_recommendations` (+source/severity CHECKs) |
| 08 | `20261225135300_aegis_rbac_seed_refresh.sql` | replaces the stale 40-row hand-seeded permission matrix with the canonical **66 rows generated from `ROLE_PERMISSIONS` in code** |
| 09 | `20261225135309_aegis_rls.sql` | RLS enabled on all 28 tables + legacy `admins`; `CREATE` revoked from REST roles on schema `public` |
| 10 | `20261225135334_aegis_storage.sql` | 4 private buckets with size/MIME limits + 4 owner-scoped `storage.objects` policies |
| 11 | `20261225135942_aegis_type_alignment.sql` | repair: 37 FK columns → exact `VARCHAR(32)` (SQLAlchemy 2.0 type propagation), found by parity checking |
| 12 | `20261225140246_aegis_index_names.sql` | repair: 6 indexes renamed to the model-generated names + missing `ix_ticket_messages_created_at` |

**Version alignment (2026-12-25):** every file's version prefix equals the
version recorded on the live project (`supabase_migrations.schema_migrations`),
so local and remote migration histories match 1:1 and the Supabase↔GitHub
integration / `supabase db push` reports no drift. Originally the 10 `aegis_*`
files carried authoring-time numbers (applied via the Management API, which
assigns its own timestamps); they were renamed to the server-assigned versions,
and the two dashboard-era legacy migrations — which existed only on the server
— were recreated as files verbatim from their recorded statements. The live
project skips all 12 on push (version-matched); on a **fresh** project the
files run in this order and converge to the same end state.

Applied history on the live project (identical to the local file names):

```
20261223190519 rbac_role_permissions_and_super_admin   (legacy)
20261223190545 rls_policies_users_rbac                 (legacy)
20261225135122 aegis_core_identity
20261225135145 aegis_projects_and_scans
20261225135158 aegis_collaboration
20261225135226 aegis_support_and_platform
20261225135238 aegis_ai_byok
20261225135300 aegis_rbac_seed_refresh
20261225135309 aegis_rls
20261225135334 aegis_storage
20261225135942 aegis_type_alignment
20261225140246 aegis_index_names
```

## 3. Authoring rules for new migrations

1. Every migration is a new numbered file — **never edit an applied migration
   file** (the two repair migrations, 09/10, are the example of the correct
   pattern: a new file, applied, then the *source* files of future installs
   updated so a fresh database converges to the same end state).
2. Every migration must contain the complete unit of work: tables +
   constraints + FKs + indexes + triggers + RLS + functions — never a bare
   `CREATE TABLE` without its indexes and policies.
3. Idempotent guards (`IF NOT EXISTS`, `DROP POLICY IF EXISTS` before
   `CREATE`) are mandatory — cold starts can race, and re-running a migration
   must be safe.
4. Model changes and migration files land **in the same commit**; the parity
   test fails otherwise.
5. Never `DROP` a table or column carrying user data without explicit owner
   authorization (production-safety rule). Deprecations are documented first.
6. Check-constraint domains must match values the application provably writes
   (engine enums, pydantic `Literal`s) — see the table in
   `DATABASE_DESIGN.md` §7; when a domain grows, extend the CHECK in a new
   migration in the same commit as the code change.

## 4. Production wiring (the one remaining operator step)

**Current state (audit F1):** the deployed Vercel app serves
`database_engine: postgresql` from an *unidentified* PostgreSQL — it is NOT
this Supabase project (`DATABASE_AUDIT.md` §2 proves it). The Supabase project
is now schema-complete and parity-verified, so it can take production traffic
unchanged. The connector's Vercel token is scope-limited (env reads denied),
so the switch is an owner action:

1. **Identify the current DB** (Vercel → Project → Settings → Environment
   Variables): check whether `DATABASE_URL` is explicitly set (it overrides
   the integration) and which `POSTGRES_URL` the Vercel↔Supabase integration
   injects.
2. **If the current DB holds real user data, export it first**
   (preserve-accounts rule): `pg_dump` from the current provider, then restore
   into the Supabase project *before* cutover — or, for small datasets,
   register the same accounts (the Super-Admin/ADMIN bootstrap env vars
   recreate and promote the owner accounts on first boot of the new DB).
3. **Point the app at Supabase**: unset any explicit `DATABASE_URL` and make
   sure the Vercel↔Supabase integration is linked to project
   `ikmopfgsmifnsycpbtfe` (POSTGRES_URL injected), or set `DATABASE_URL`
   explicitly to the project's pooled connection string (Session pooler,
   `?sslmode=require`).
4. **Redeploy and verify**: `GET /api/health` must report
   `database_engine: "postgresql"`, `super_admin_exists: true` (after the
   bootstrap env step), and a full registration → project → scan flow must
   persist (rows visible in the Supabase Table Editor).
   *Safety net:* since the crash-proof boot change, a malformed or
   unreachable `DATABASE_URL` no longer 500s the whole deployment — the app
   falls back to a writable SQLite database and `/api/health` reports
   `database_fallback: true` with the sanitized connection error, so a bad
   cutover is a visible warning, not an outage.
5. **Rollback plan**: the previous DATABASE_URL value — switching the env var
   back and redeploying restores the previous database unchanged (no
   destructive step is involved in the cutover itself).

## 5. Verification queries (parity check, runnable any time)

Three catalog queries produce a live dump; compare against
`python scripts/schema_manifest.py --dump`:

```sql
-- columns (types, nullability, defaults)
SELECT c.relname AS table_name, a.attname AS column_name,
       format_type(a.atttypid, a.atttypmod) AS data_type,
       a.attnotnull AS not_null,
       pg_get_expr(d.adbin, d.adrelid) AS column_default
FROM pg_attribute a
JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname='public' AND c.relkind='r' AND a.attnum>0 AND NOT a.attisdropped
ORDER BY c.relname, a.attnum;

-- constraints (PK / UNIQUE / FK with ON DELETE action / CHECK)
SELECT conrelid::regclass::text AS tbl, conname, contype,
       pg_get_constraintdef(oid) AS def
FROM pg_constraint WHERE connamespace='public'::regnamespace
ORDER BY 1, conname;

-- indexes
SELECT tablename, indexname, indexdef FROM pg_indexes
WHERE schemaname='public' ORDER BY tablename, indexname;
```

The 2026-12-25 run of the full diff returned: **0 column mismatches (284
compared across 28 tables), 0 FK mismatches (47 compared), 0 unique-constraint
mismatches (10 compared), 0 missing indexes (66 expected + 7 documented
intentional extras)**.

## 6. Backups & recovery

- Supabase daily backups apply to the project (plan-dependent); before any
  risky manual change, take an explicit dump:
  `pg_dump "$DATABASE_URL" -Fc -f aegis-backup-$(date -u +%Y%m%dT%H%M%Z).dump`.
- The SQLite dev database is a file (`aegis.db`) — copy the file (and the
  sibling `.aegis_secret`, which the secret-key derivation needs to keep
  sessions valid) to back up a local environment.
- Restores of the app must preserve `users.role` values and the bootstrap
  accounts; the app's own `_ensure_schema` is additive and will not undo or
  "fix" a restored database by dropping anything.
