# DATABASE AUDIT (2026-12-27, live catalog queries)

Project audited: `ikmopfgsmifnsycpbtfe` (eu-west-1, PG 17.12) — the only
project visible to the connected Supabase account.

## 1. Schema inventory (verified live)

| Metric | Count |
|---|---|
| Public tables | 31 |
| Tables with RLS enabled | **31 / 31** |
| Foreign keys | 51 |
| Unique constraints | 11 |
| Indexes | 119 |
| `auth.users` rows | 0 (GoTrue unused by this app) |
| `public.users` rows | 3 (all SUPER_ADMIN, active, verified) |
| scans / projects rows | 0 / 0 |

RLS posture (from 2026-12-27 hardening): RLS enabled on every public table,
**no policies/grants for `anon`/`authenticated`** (deny-by-default via REST);
the backend connects as `postgres` (BYPASSRLS) and is the authorization
layer. `init_db()` re-enforces this at startup on PostgreSQL. No
`FORCE ROW LEVEL SECURITY` by design.

## 2. The two-project problem (PF-01)

Production Vercel `DATABASE_URL` targets pooler project
**`koidvejsmviqocbkclgr`** (us-east-1) — a *different* Supabase project
that is not visible from the connected account, and whose password fails
(`FATAL: password authentication failed` in live `/api/health`). The app
therefore runs on ephemeral SQLite in production.

- `ikmopfgsmifnsycpbtfe` (this repo's migrations applied, 15 files):
  holds schema + 3 Super Admins; no end-user data.
- `koidvejsmviqocbkclgr` (unknown contents): possibly the historical
  runtime DB with real user data. **The owner must declare which project
  is canonical.** Fix instructions: `PRODUCTION_FAILURES.md` PF-01.
- Rule going forward: exactly one `DATABASE_URL`; `/api/health` prints the
  numeric engine + `config_warnings` so drift is visible in seconds.

## 3. Migrations (repo ↔ remote parity: 15 = 15)

`20261223190519` rbac_role_permissions_and_super_admin ·
`20261223190545` rls_policies_users_rbac · `20261225135122` aegis_core_identity ·
`20261225135145` aegis_projects_and_scans · `20261225135158` aegis_collaboration ·
`20261225135226` aegis_support_and_platform · `20261225135238` aegis_ai_byok ·
`20261225135300` aegis_rbac_seed_refresh · `20261225135309` aegis_rls ·
`20261225135334` aegis_storage · `20261225135942` aegis_type_alignment ·
`20261225140246` aegis_index_names · `20261227080227` aegis_storage_policy_fix ·
`20261227080558` aegis_rls_enable_all_public_tables ·
`20261227085423` aegis_developer_permissions_review.

All additive; no destructive migrations; no production data deleted during
recovery. `supabase/config.toml` is absent (noted in backlog; CLI-based
preview branches still work via the GitHub integration).

## 4. Supabase Auth configuration (corrected 2026-12-27)

Before: `site_url=http://localhost:3000`, `uri_allow_list=""`, Google
provider disabled, no custom SMTP. After (`update_auth_config`):
`site_url=https://aegisreview-ai.vercel.app`,
allowlist = production origin + localhost dev origins. App mail does **not**
flow through Supabase's mailer (app sends its own SMTP) — set `SMTP_*` in
Vercel for reset/verify mail (PF-03).

## 5. Integrity checks performed

- FK/unique/index counts above; unique `(user_id, permission)` on
  `user_permissions`; unique email per user (case-insensitive lookup in app).
- Ownership isolation verified over HTTP (cross-user scan/project → denied).
- Developer-approval tables (`user_permissions`,
  `developer_approval_events`) created with FKs + RLS in migration
  `20261227085423`; regression-tested in `tests/test_security_hardening.py`.

## 6. Not done / backlog

- No `supabase/config.toml` (optional; enables local CLI parity).
- No PITR/backup verification possible from connector (check in dashboard).
- Decide canonical project (PF-01) before any further data-writing deploys.
