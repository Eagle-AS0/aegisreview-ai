# Database Integrity & Reconciliation — Phase 12 (2026-12-26)

## Production database identity (PR-009)

- Prod `DATABASE_URL` hostname: **`pooler.supabase.com`** (a Supabase
  connection pooler) — `/api/health` `database_host_domain` field (added so
  provenance is visible without exposing credentials; the exact project ref
  travels in the DB username and is deliberately not exposed).
- **The dashboard-connected Supabase project `ikmopfgsmifnsycpbtfe`
  (eu-west-1, PG 17, ACTIVE_HEALTHY) is NOT what prod uses.** Proof: while
  prod served smoke traffic (account + project + 2 scans persisted), the
  dashboard project still showed `users=3` (owner accounts only) and **0
  rows** in every app table. Its 12 migrations (20261223190519 →
  20261225140246; rbac → rls → storage → type_alignment → index_names), 29
  RLS-enabled tables and 4 storage buckets are ready but unused by prod.
- Prod DB schema **had drifted** (PR-002): `findings` predated
  `verification_state`/provenance columns. Repaired 2026-12-26 by the
  additive reconciler (`aegis/db.py::_reconcile_columns`, PR #66): every
  mapped table is compared to the live schema; missing columns are ADDED
  (nullable, scalar defaults backfilled); no drops, no type changes, no
  table recreation, no resets. Verified: prod smoke 51990442516 all-PASS.

## Integrity guarantees in code

- FKs with `ondelete=CASCADE` (scans→findings), unique constraints, indexes
  (`_ensure_indexes`, IF NOT EXISTS).
- RLS: dashboard schema 29/29 tables enabled; `relforcerowsecurity=0`
  reviewed — owner-role sessions bypass RLS by Postgres design; the app
  connects as the non-owner postgres role; behavior documented, not changed
  (no weakening).
- Fingerprint-based triage state survives rescans (open/fixed/ignored/
  false-positive) — covered by API tests.
- Audit trail: `log_action` events (e.g. `scan.upload_guard` on blocked
  zip-slip members).

## Integrity tests

- `tests/test_database.py` (migration/model integrity), 
  `tests/test_schema_drift.py` (new — drift add+backfill+idempotence+data
  preservation),
- Full suite **479 passed** on 2026-12-26 (173 s) including a real SQLite
  fallback engine and Postgres-class query paths.

## Data-protection constraints honored

- No prod user data used as test data (QA probe account
  `qa-probe@aegis.dev` only; owner accounts untouched).
- No DB resets, no table recreation, no user deletion at any point.

## Owner decisions required

1. **PR-009:** keep the current (now reconciled) prod DB, or repoint prod
   `DATABASE_URL` to the dashboard project `ikmopfgsmifnsycpbtfe` (migrations
   + RLS ready; would consolidate data). Any repoint must be a deliberate
   cutover with a backup of both databases first.
2. **PR-010:** Super Admin consolidation (3 accounts → 1) on the dashboard
   project — requires explicit authorization + verified backup.
