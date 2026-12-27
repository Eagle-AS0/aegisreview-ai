# DATABASE AUDIT (2026-12-27)

## Production database: Supabase `koidvejsmviqocbkclgr` (owner-confirmed)
- Access via pooler `aws-2-us-east-1.pooler.supabase.com:6543` (session
  pooler 5432 also valid). Schema drift self-healing: `_reconcile_columns()`
  (additive, idempotent) runs on cold start; proven live 2026-12-26 (fixed
  findings.verification_state drift → 500s became 200s).
- **Current incident PF-1:** Vercel DATABASE_URL password rejected → prod on
  SQLite fallback. Fix = owner updates the env var (PRODUCTION_FAILURES.md).

## Supabase dashboard project `ikmopfgsmifnsycpbtfe` (staging/unused)
- 29 public tables, 29/29 RLS enabled; users=3 (owner accounts), app rows 0.
- 12 migrations (20261223190519→20261225140246) — version-controlled.
- PR #74 (parallel session) strengthened RLS: revoked REST grants + repaired
  storage owner policies. Connector access to koidvejsmviqocbkclgr: 403
  (different org) — owner must invite the account for direct SQL review.

## Integrity guarantees (code + tests)
- FKs with CASCADE (scans→findings etc.), unique constraints, 66 indexes;
  ownership enforced per-row in queries (owned_scan/owned_project) AND by
  RLS; identity table users(provider, provider_sub) UNIQUE → no duplicate
  profiles from OAuth; developer_requests unique per user (no duplicate
  applications); password_resets hashed + single-use + newest-wins.
- Newly registered users: verified appearing in DB by test suite (register →
  me → profile) and by prod smoke (QA probe account persisted across runs).
