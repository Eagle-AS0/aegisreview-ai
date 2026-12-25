# SUPABASE CONFIGURATION AUDIT — incident 2026-12-25

**Project:** `ikmopfgsmifnsycpbtfe` ("amansaiyed.dev@gmail.com's Project"),
eu-west-1, PostgreSQL 17.12 — inspected live during the incident.

## 1. Availability & connectivity — ✅ HEALTHY

| Check | Result |
|---|---|
| Project status | `ACTIVE_HEALTHY` |
| Database service health | `healthy: true` |
| Connection pooler health | `healthy: true` |
| Direct host | `db.ikmopfgsmifnsycpbtfe.supabase.co` (verified via project record) |

**Conclusion:** the outage is **not** Supabase-side.

## 2. Migration history — ✅ CONSISTENT (12/12 match local files)

Server-recorded versions (`supabase_migrations.schema_migrations`):

```
20261223190519 rbac_role_permissions_and_super_admin   (legacy, dashboard era)
20261223190545 rls_policies_users_rbac                 (legacy, dashboard era)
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

Every version has a matching local file in `supabase/migrations/` (the two
legacy files were recreated verbatim from the recorded statements; the ten
`aegis_*` files were renamed to the server-assigned versions — commit
`2b470b0`, PR #31). The GitHub integration's earlier
*"Remote migration versions not found"* error (14:32 UTC) was caused by the
original authoring-time numbering and is **fixed and verified**: the
integration's check on `main` reports success, and `list_migrations` still
shows exactly 12 — nothing re-ran, nothing changed.

## 3. Schema — ✅ ZERO DRIFT vs application models

Verified 2026-12-25 via catalog diff against `scripts/schema_manifest.py`
(28 tables + legacy `admins`): 284 columns, 47 foreign keys (ON DELETE
actions match), 10 unique constraints, 28 PKs, 66 indexes — 0 mismatches
(see `docs/database/DATABASE_TEST_REPORT.md` §4). CHECK domains and the two
native enums match the values the application writes (13 live probes).

## 4. Row Level Security — ✅ deny-by-default everywhere

- RLS enabled on all 28 app tables + legacy `admins` (migration
  `20261225135309`); zero SELECT/INSERT/UPDATE/DELETE policies for the REST
  roles except two dormant JWT-email policies on `users` (documented in
  `docs/database/RLS_SECURITY.md`; the app never issues Supabase Auth JWTs —
  `auth.users` is empty by design, the app owns its own bcrypt+JWT auth).
- `CREATE` revoked from `anon`/`authenticated` on schema `public`.
- The application authorizes server-side from `users.role`; RLS is the wall
  behind it, never disabled for convenience.

## 5. Storage — ✅ private-by-default

4 buckets (`project-uploads` 25 MB, `security-reports` 10 MB,
`chat-attachments` 10 MB, `profile-avatars` 2 MB) — all `public=false`, each
with size limit + MIME allow-list, and exactly 4 owner-scoped
`storage.objects` policies keyed on `(storage.foldername(name))[1] =
auth.uid()::text`. No public bucket, no anon policy. Nothing to fix.

## 6. Data state (counts only, no values)

- `users`: 3 rows, all `SUPER_ADMIN` (legacy owner + the two accounts created
  for the owner during this incident; password hashes stored bcrypt-only).
- `role_permissions`: 66 canonical rows; `platform_settings`: 3 rows.
- Everything else: empty (Supabase has never received production traffic —
  the deployed app points elsewhere; see `docs/database/DATABASE_AUDIT.md`).
- **Data preservation:** no prod records exist here to preserve; nothing was
  deleted, reset, or overwritten during the incident.

## 7. Auth configuration — ✅ compatible, honestly unused

- Supabase Auth is **not** used by the application (own JWT auth);
  `auth.users` = 0. OAuth (Google/GitHub/Microsoft/Apple) is implemented
  server-side in the app with provider secrets in environment variables —
  callback URIs are `{origin}/api/auth/oauth/{provider}/callback`
  (see `docs/11-auth-setup.md`). No Supabase Auth redirect-URL changes are
  required for recovery.
- API keys: not consumed by the app (server connects to Postgres directly);
  publishable/secret keys were never placed in the frontend (grep-verified —
  no Supabase references in `aegis/static/**`).

## 8. Mismatches found & their fixes

| # | Mismatch | Fix | Status |
|---|---|---|---|
| 1 | Local migration files' version numbers ≠ server-recorded versions (broke the GitHub sync) | renamed 10 files + recreated 2 legacy files verbatim (`2b470b0`) | **FIXED AND VERIFIED** (integration check green on `main`) |
| 2 | Legacy migrations had no local files; fresh installs would miss the pre-migration `userrole`/`users`/`admins` objects | guarded prerequisite block added to legacy file 1 | **FIXED AND VERIFIED** (file-level; full fresh-install run pending — see report) |
| 3 | Production app not connected to this project (pre-existing, audit F1) | cutover runbook `docs/database/DATABASE_MIGRATIONS.md` §4; blocked on owner env step | **BLOCKED (owner action)** — and must NOT be rushed during an availability incident |

## 9. Rules observed during this audit

No tables created/dropped, no RLS disabled, no policies weakened, no data
reset, no duplicate tables, no service keys in the frontend. The only writes
to the project during the incident window were the two owner-requested Super
Admin rows (§6).
