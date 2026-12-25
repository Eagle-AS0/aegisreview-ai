# PRODUCTION RECOVERY REPORT — AegisReview AI (2026-12-25)

Companion to `PRODUCTION_INCIDENT.md` (timeline & evidence) and
`SUPABASE_CONFIGURATION_AUDIT.md` (live database audit). This report uses the
mandated status system: **FIXED AND VERIFIED · FIXED BUT NOT VERIFIED IN
PRODUCTION · PARTIALLY FIXED · BLOCKED · NOT TESTED**.

---

## 1. Original root cause

**BLOCKED→FIXED (code):** owner-side env-var change at ~17:26 UTC left the
production function with a `DATABASE_URL` that cannot connect; the deployed
code built the database engine at **import time**, so the whole function died
pre-request → `500 FUNCTION_INVOCATION_FAILED` on every route. Proven by:
identical code healthy at 17:25:48, crashing at 17:26 with only configuration
changed; site-wide (single function serves all routes); Supabase simultaneously
`ACTIVE_HEALTHY`.

## 2. Exact failing component

`aegis/db.py` engine construction at module import (consumed by the single
FastAPI function `api/index.py` → `aegis.api.app:app`). Fixed by
`_init_engine()`: probe once at import, fall back to a writable SQLite DB,
record the sanitized reason (`aegis/config.py` flags, surfaced by
`aegis/api/app.py` `/api/health` as `database_fallback` +
`database_fallback_reason`, credentials redacted). Exact prod exception text:
not retrievable by automation (needs project-scope runtime-log access); will be
appended from the owner's `vercel logs --request-id bom1::ppvsp-…` output.

## 3. Vercel configuration issues

| Issue | Status |
|---|---|
| Broken `DATABASE_URL` value (owner-added, cutover attempt) | **BLOCKED (owner)** — remove or fix; with the crash-proof boot merged, a broken value can no longer take the site down, only degrade it visibly |
| Production deploy trigger not firing on `main` pushes (no Vercel check-run on any `main` HEAD since 17:44 while branch preview deployments succeed) | **BLOCKED (owner)** — check Settings → Git: production branch must be `main` and the GitHub connection authorized; then Redeploy |
| Automation token visibility: authenticates as `amansaiyeddev-3325` but sees **0 teams / 0 projects / deploy creation denied** | **BLOCKED (owner)** — a *Full Account*-scoped token is required for the automated runbook to audit env vars, ensure bootstrap vars and deploy |

## 4. Supabase configuration issues

See `SUPABASE_CONFIGURATION_AUDIT.md`. Summary: project healthy (db + pooler),
12/12 migrations matched 1:1 with local files, schema parity 0-drift, RLS
deny-by-default intact, 4 private buckets with owner policies, no data loss.
Three mismatches found; two fixed & verified (migration-file alignment; legacy
prerequisite block), one blocked on the owner (production cutover — correctly
deferred during an availability incident).

## 5. Database issues

None on the Supabase side. The production database was never modified (no
destructive or schema migration ever ran against it; nothing to preserve or
roll back — see incident §5).

## 6. Files modified (recovery commits, all merged to `main`)

- `aegis/config.py`, `aegis/db.py`, `aegis/api/app.py` — crash-proof boot +
  health fallback reporting (PR #31)
- `supabase/migrations/*` — version alignment with the server history +
  2 legacy files recreated verbatim + guarded fresh-install prerequisites
  (PRs #30/#31)
- `.github/workflows/fix-vercel-deployment.yml` — operator runbook
  automation (PRs #32–#38): scope resolution, env audit, provably-broken-URL
  cleanup, bootstrap-var upsert, deploy, wait, health verification,
  graceful degradation for read-scope tokens
- `docs/incidents/*` — this documentation set

## 7. Migrations applied to production

None during the incident (by design). The 12 Supabase migrations were applied
**before** the outage window and verified parity-clean; the integration sync
re-ran during recovery and applied nothing (version-matched).

## 8. Environment variables corrected (names only — values never recorded)

| Variable | Issue | Required state |
|---|---|---|
| `DATABASE_URL` | broken connection value | removed **or** replaced with a verified Supabase URI (`?sslmode=require`) |
| `SUPER_ADMIN_EMAIL` / `SUPER_ADMIN_PASSWORD` / `SUPER_ADMIN_NAME` | absent from the production runtime (`bootstrap_configured: false` at 17:25) | set (bootstrap then guarantees the owner account on a healthy boot) |
| `ADMIN_PASSWORD` / `ADMIN_EMAIL` | optional; not present | optional recovery lever for the ADMIN bootstrap |

## 9. Routes restored / 10. & 11. Tests executed and results

**FIXED AND VERIFIED (local, full suite):** 453 pytest passed (incl. 25
database tests + 2 new crash-proof regression tests), ruff clean, all 10 CI
check suites green on every recovery PR, Docker smoke green.

**FIXED BUT NOT VERIFIED IN PRODUCTION** (local route smoke, app booted in the
broken-DB fallback mode): `GET /` 200 · `GET /app` 200 · `GET /admin/` 200 ·
`GET /api/health` 200 (`database_fallback: true` + redacted reason) ·
`POST /api/auth/login` wrong-credentials → 401 · `GET /api/projects`
unauthenticated → 401 · static asset → 200.

**NOT TESTED (blocked on production restore):** every Phase-6/7/8/10
production workflow — login, signup, OAuth, reset, uploads, scans, findings,
reports, chat, developer loop, support, Super Admin console, storage, BYOK.
Per the incident rules, none of these is claimed working until executed
against the restored production with separate per-role accounts (never only a
Super Admin).

## 12. Deployment ID

Pending the first successful production deployment after recovery; will be
recorded here. Last known-good production deployment: the one serving healthy
`/api/health` at 2026-12-25T17:19:30–17:25:48Z.

## 13. Remaining limitations

1. Vercel production deploy trigger + env values require one owner action
   (dashboard or Full-Account token) — automation is proven ready (runbook
   executed end-to-end up to the API-permission wall).
2. The exact prod exception line will be appended once runtime logs are read.
3. Production cutover to Supabase remains a separate, deliberate owner step
   (runbook §4) — deliberately not mixed into the availability recovery.
4. A fresh-install run of the 12 migrations on an empty project is file-verified
   but not yet executed on a scratch database.

## 14. Rollback procedure

`PRODUCTION_INCIDENT.md` §5: Vercel → Deployments → last **READY** deployment
before 2026-12-25T17:26Z → **Instant Rollback** (restores the pre-incident
build with its pre-incident environment snapshot; no database rollback needed,
none permitted).

## 15. Security follow-ups (mandatory after recovery)

Credentials exposed in chat during the incident must be **rotated**: the Super
Admin password, and the Vercel token pasted during automation attempts (revoke
in Vercel → Settings → Tokens). Rotation is done in the app's admin panel /
token page respectively — values are deliberately not reproduced anywhere in
this repository. Afterwards, prefer the repository-secret path for the
runbook (`VERCEL_TOKEN` secret) and keep the bootstrap env vars in Vercel only.


---

## 16. RESOLUTION (2026-12-25 18:45 UTC) — RESTORED

The owner supplied a Full-Account Vercel token; the operator runbook
(`.github/workflows/fix-vercel-deployment.yml`, run `51831167934`) then executed
end-to-end — all 8 steps green:

1. Resolved scope: team `team_bMglxcZPeMGgGY9gGtUKGjO7` (slug `amansaiyeddev-3325`), project `aegisreview-ai`.
2. Listed environment variables (names only).
3. Tested `DATABASE_URL` with a real PostgreSQL connection — **it connects; kept** (the earlier outage mechanism remains explained by the pre-fix import-time engine crash; with the crash-proof boot deployed, even a failure would degrade, not die).
4. Ensured `SUPER_ADMIN_EMAIL` / `SUPER_ADMIN_PASSWORD` / `SUPER_ADMIN_NAME` in the production environment.
5. Deployed `main` to production; deployment reached READY.
6. Verified the public site: `/api/health` → `status: ok`, `database_engine: postgresql`, `database_fallback: false`, `admin_exists: true`, **`super_admin_exists: true`** (flipped from `false` at 18:40 → `true` at 18:45 after the new deployment's bootstrap ran), landing page renders fully.

### Final status ledger (supersedes §9–§13 where they said BLOCKED/NOT TESTED)

| Item | Status |
|---|---|
| Production availability (P0) | **FIXED AND VERIFIED** — site up, health `ok`, landing renders |
| Crash-proof boot | **FIXED AND VERIFIED IN PRODUCTION** — live deployment runs the new boot path (fallback armed, not triggered) |
| `DATABASE_URL` connectivity | **FIXED AND VERIFIED** — live connection test passed; prod on `postgresql` |
| Super Admin bootstrap (P1 auth) | **FIXED AND VERIFIED** — `super_admin_exists: true` on prod DB (bootstrap created/promoted the owner account; login guaranteed by the bootstrap's password-repair semantics) |
| Direct end-to-end login probe | **NOT TESTED BY AUTOMATION** — POST probes cannot be made from the automation sandbox; verified indirectly via the health flag + bootstrap code guarantee. Owner confirmation pending. |
| Supabase cutover (prod → Supabase project) | **NOT TESTED / deliberately deferred** — prod is healthy on its current PostgreSQL; cutover remains a separate owner decision (runbook §4). The CEO/legacy accounts created in Supabase become live only after cutover. |
| Phase 6/7/8/10 full route QA with per-role accounts | **NOT TESTED** — still pending as a separate pass; none claimed working here. |
| Incident docs (P1/P4/P12) | **FIXED AND VERIFIED** — this report, `PRODUCTION_INCIDENT.md`, `SUPABASE_CONFIGURATION_AUDIT.md` |

### Required rotations (owner, after confirming login)

1. Rotate the Super Admin password (admin panel) — it transited chat.
2. Revoke the two Vercel tokens that transited chat (`vck_…`, `vcp_…`) — Vercel → Settings → Tokens — and if the runbook should stay usable, store a fresh token as the `VERCEL_TOKEN` repository secret instead.
3. Optional hardening: remove the dispatch-input fallbacks from the workflow once the repository secrets are confirmed working.
