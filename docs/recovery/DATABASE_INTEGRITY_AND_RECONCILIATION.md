# Database Integrity & Reconciliation — Phase 12 (updated 2026-12-27)

## Production database identity (PR-009) — RESOLVED by owner decision

**Owner decision (2026-12-27): keep the current production database.** The
prod Supabase project is **`koidvejsmviqocbkclgr`** (owner-confirmed via the
Supabase dashboard; the automation's connected Supabase account has no
access to it — 403 — which is exactly why it stayed invisible during the
investigation). Connection stays via the Supabase pooler:
`/api/health` → `database_host_domain: pooler.supabase.com` (health shows
the hostname only, never credentials; the full DATABASE_URL lives only in
Vercel env vars).

- **Owner visually confirmed (2026-12-27) the two expected post-repair
  signatures on this database**, independently validating the diagnosis:
  1. **new columns** added by the additive reconciler (PR #66) — at minimum
     `findings.verification_state`, `findings.verified_by_name`,
     `findings.verified_at`, `findings.review_notes`, and
     `users.phone`/`users.bio` where absent — with no columns dropped and
     no tables recreated;
  2. **QA smoke rows** — user `qa-probe@aegis.dev` ("QA Probe (automated)"),
     project "QA Smoke Project", 2 scans, 4 findings, 1 report — created by
     prod smoke runs 51986940477 / 51990442516, never from owner personal
     data.
- **QA probe rows policy:** recommended to KEEP — the smoke test reuses this
  dedicated account (register-or-login), so future runs stay idempotent and
  no owner data is ever used for testing. If the owner later wants them
  removed, the procedure is: explicit authorization → backup export first →
  delete only QA-probe-owned rows → next smoke run recreates the probe
  account (noted so the decision is informed). Not executed.
- The dashboard-connected project `ikmopfgsmifnsycpbtfe` (12 migrations,
  29 RLS tables, 4 buckets) is now explicitly a **staging/unused** asset —
  not the production DB. No repointing performed; its data remains untouched
  (owner accounts only, 0 app rows).
- **Pending:** direct SQL review (RLS status, migration history) on
  `koidvejsmviqocbkclgr` requires Supabase access the automation currently
  lacks — either invite the connected account to that project's organization
  or reconnect the connector with an authorized account. The app-level
  verification (smoke 10/10, schema probe ok) stands regardless.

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

## Owner decisions

1. **PR-009 — RESOLVED (2026-12-27):** keep current prod DB
   (`koidvejsmviqocbkclgr`); no repointing. See top section.
2. **PR-010:** Super Admin consolidation (3 accounts → 1) on the dashboard
   project — requires explicit authorization + verified backup.
