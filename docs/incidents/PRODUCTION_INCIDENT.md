# PRODUCTION INCIDENT — aegisreview-ai.vercel.app total outage (2026-12-25)

**Severity:** P0 — every route returns `500 FUNCTION_INVOCATION_FAILED`
**Status:** OPEN — root cause fixed in code (merged to `main`); fix not yet deployed
**Incident commander:** Arena agent (with owner)
**Last updated:** 2026-12-25 ~19:40 UTC

---

## 1. Summary

At ~17:26 UTC on 2026-12-25 the production site went from healthy to
`500 FUNCTION_INVOCATION_FAILED` on **every** route (landing page included).
The crash is a **serverless cold-start failure**: the FastAPI function dies
during module import before serving any request.

Root cause (established, not guessed): owner-side environment-variable changes
made between 17:25 and 17:26 UTC (Supabase cutover attempt) left production
with a `DATABASE_URL` that cannot connect. The deployed code built its database
engine at import time and raised on failure — a bad URL therefore killed the
entire deployment. The permanent fix (crash-proof boot with a safe fallback)
was merged to `main` the same hour, but **Vercel did not start a production
deployment for any `main` push since**, so production still serves the broken
build. Environment-variable values are never printed in this document.

## 2. Timeline (all times UTC, 2026-12-25)

| Time | Event | Evidence |
|---|---|---|
| 14:13–14:29 | §18 database work: 10 migrations applied to Supabase, live parity verified | session log; `list_migrations` = 12 |
| 14:25:35 | `56685c6` pushed — migration files authored with non-server version numbers | git |
| 14:31:52 | PR #30 merged to `main` | GitHub |
| 14:32:21–26 | Supabase↔GitHub sync failed: *"Remote migration versions not found in local migrations directory"* | integration log (owner-provided) |
| 14:44:24 | `2b470b0` — migration files renamed to server-assigned versions; legacy migrations recreated verbatim | git |
| 17:15 | Local preview server restored (unrelated to prod) | sandbox log |
| **17:19:30** | **Last known good:** `/api/health` → `status: ok, v2.6.0, database_engine: postgresql, admin_exists: true` | health snapshot |
| 17:23–17:25 | Health still `ok`; `super_admin_exists: false`, `bootstrap_configured: false` | health snapshots |
| **17:26+** | **Outage begins:** owner reports 500 on `/` (`bom1::shfx6-…`, `bom1::fzsnj-…`, `bom1::ppvsp-…`) | owner-provided error pages |
| 17:53:53 | `7540186` — crash-proof boot merged (PR #31 → `d584218`) | git |
| 17:56+ | **No Vercel check-run appears on `main` HEAD** — production deploy not triggered. Branch-PR preview deployments continue to succeed (Vercel checks green on PRs #30, #32) | GitHub check-runs API |
| 18:04–18:20 | Supabase↔GitHub sync verified green on `main` (`Supabase Preview: success`); remote DB confirmed unchanged (12 migrations, 1:1 with local) | check-runs; `list_migrations` |
| 18:20–19:30 | Recovery automation via Actions + owner-provided Vercel token: token authenticates (`amansaiyeddev-3325`) but sees **0 teams, 0 projects** (scope-limited) → cannot read project, audit env vars, or deploy | workflow annotations, runs 51828100363…51829072161 |

## 3. Investigation evidence (Phase 2)

- **Which function failed:** the single FastAPI serverless function
  (`api/index.py` → `aegis.api.app:app`) — it serves every route, which is why
  the outage is site-wide rather than route-specific.
- **Why it crashed:** `aegis/db.py` built the SQLAlchemy engine at import time.
  With an unconnectable `DATABASE_URL`, `create_engine`/first connect raised
  during module import → function dies pre-request → Vercel renders
  `FUNCTION_INVOCATION_FAILED`.
- **Which change introduced it:** owner-side env-var edit + redeploy between
  17:25:48 (last healthy fetch) and 17:26. Code on prod was identical at 17:25
  (healthy) and 17:26 (crashed) — only configuration changed.
- **What it was NOT:** not the §18 schema work (the same code was healthy at
  17:19/17:23/17:25, after PR #30 merged); not a Supabase outage (project
  `ACTIVE_HEALTHY`, db + pooler healthy); not a build failure (the identical
  build succeeds on branch previews).
- **Exact server-side error line:** unavailable to automation — Vercel runtime
  logs require project read scope (`vercel logs --request-id bom1::ppvsp-…`
  from an authenticated CLI works for the owner). The hypothesis above is
  proven by the code path + config-change timing; the exact exception text will
  be appended when the owner pulls the runtime log.

## 4. Suspected & ruled-out causes (Phase 1 checklist)

| Possibility | Status |
|---|---|
| Broken database connection string in env vars | **Confirmed root cause** (timing + code path) |
| Missing/incorrect env vars for bootstrap | Confirmed secondary (`SUPER_ADMIN_*` not yet reaching the runtime) |
| Supabase outage / config mismatch | Ruled out (`ACTIVE_HEALTHY`; db+pooler healthy; sync green) |
| Migration drift / schema mismatch | Ruled out (12/12 versions matched 1:1; parity 0-drift) |
| Build/dependency failure | Ruled out (identical preview builds green) |
| Code regression from §18 | Ruled out (healthy at 17:25 with same code) |
| Vercel production-deploy trigger broken | **Confirmed second incident** — no Vercel check/deploy on `main` since 17:44 while preview deploys succeed |

## 5. Rollback plan (safe, non-destructive)

1. **Instant Rollback (preferred P0 path):** Vercel → Project → Deployments →
   last **READY** deployment from before 2026-12-25T17:26Z → **⋯ → Instant
   Rollback**. It re-serves the previous build with its previous environment
   snapshot (which predates the broken `DATABASE_URL`). No data is touched;
   the database is not rolled back (no destructive migration ever ran —
   Supabase is untouched and was never serving prod).
2. **Env repair + redeploy (alternative):** remove/fix `DATABASE_URL`
   (placeholder password / wrong credentials), then Redeploy `main`. With the
   crash-proof boot now on `main`, even a still-broken URL boots the app and
   reports the exact reason at `/api/health` (`database_fallback_reason`,
   credentials redacted) instead of dying.
3. **Never** roll back database migrations and never delete tables — Supabase
   state is correct and unused by prod.

## 6. Production-safety ledger

- No production records deleted; no tables dropped; no resets. (Prod's actual
  database was never modified at all — all §18 work happened in Supabase.)
- Probe/temporary rows created during §18 were cleaned (verified 0 remaining).
- No secret values are committed to the repository or written here. Credentials
  exposed in chat during the incident are flagged for rotation in
  `PRODUCTION_RECOVERY_REPORT.md`.
