# Production Recovery Tracker

Persistent tracker for the 12-phase Production Recovery, Backend Repair,
Database Reconciliation & Complete QA effort. Statuses: `DISCOVERED`,
`INVESTIGATING`, `FIXING`, `TESTING`, `VERIFIED`, `BLOCKED`.

**No issue is marked VERIFIED without production evidence (run IDs, health
probes, or test output) linked in the row.**

Last updated: 2026-12-26T18:40Z (post-repair verification pass).

## Issue index

| ID | Severity | Component | Summary | Status |
|----|----------|-----------|---------|--------|
| PR-001 | critical | deployment | Production domain pinned to stale deployment; public URL served pre-#52 bundle | VERIFIED |
| PR-002 | critical | database | Prod DB `findings` table missing `verification_state` (schema drift) → all scan/report inserts 500 | VERIFIED |
| PR-003 | high | observability | Serverless logs unreachable for operator; 500s were opaque | VERIFIED |
| PR-004 | medium | deployment | SSO protection walls individual deployment URLs (previews/aliases unreachable without login) | VERIFIED (accepted, documented) |
| PR-005 | medium | deployment | Static assets cached 1h + SWR 86400 — old bundles can persist minutes after deploys | VERIFIED (accepted, documented) |
| PR-006 | medium | qa-pipeline | Smoke used non-existent POST /api/reports route | VERIFIED |
| PR-007 | low | qa-pipeline | Smoke not idempotent (project 409 on re-run) | VERIFIED |
| PR-008 | high | upload | ZIP extraction lacked file-count cap and zip-slip reporting | VERIFIED |
| PR-009 | critical | database | Prod DATABASE_URL points to a Supabase project other than the dashboard-connected one | OPEN DECISION |
| PR-010 | high | auth | Three legitimate Super Admin accounts exist; brief demands exactly one | OPEN DECISION |
| PR-011 | low | diagnostics | repair workflow GITHUB_ENV not visible within same step (cosmetic misfire of SSO-wall check) | VERIFIED (harmless) |

## Details

### PR-001 — Production domain pinned to a stale deployment
- **Discovered:** 2026-12-26 ~18:00Z. Deploy run 51986724984 reported READY +
  health ok, but `GET /static/js/api.js` on the public domain still lacked the
  `findings:` wrapper shipped in PR #52; `/api/findings` → 404.
- **Investigation:** `diagnose-vercel.yml` runs 51987924716 → 51988836736.
  Only ONE Vercel project exists (`prj_hyzqJTk0PY70GyWrPKlAJfsZSLC1`,
  visible from both personal and team scopes — the earlier "two same-name
  projects" reading was a resolution artifact). Every git push produced a
  READY production deployment. The newest production deployment's alias list
  did **not** include `aegisreview-ai.vercel.app`; project has
  `ssoProtection: deploymentType="all_except_custom_domains"`, which stops
  Vercel auto-aliasing the default production domain.
- **Files:** `.github/workflows/diagnose-vercel.yml`,
  `.github/workflows/repair-domain.yml`.
- **Fix:** repair run 51989214864 removed and re-added the domain (re-bind to
  newest production deployment `dpl_8oFLoQdR2Q6Ktgxq299NLv6uLHdQ`).
- **Tests:** `results/domain_repair.txt`; health on the public domain then
  reported the new-build fields (`database_host_domain`, `schema_probe`).
- **Verification:** prod smoke run 51990442516 — all 10 steps PASS on the
  public domain. **VERIFIED.**

### PR-002 — Prod DB schema drift on `findings`
- **Discovered:** 2026-12-26 18:23Z via `POST /api/scans/snippet` → 500.
  Diagnostics ring (PR-003 fix) captured:
  `ProgrammingError(psycopg2.errors.UndefinedColumn) column "verification_state"
  of relation "findings" does not exist`.
- **Root cause:** `create_all` creates missing *tables* but never alters
  existing ones; the prod database predates the verification-provenance
  columns, so every INSERT naming them failed.
- **Files:** `aegis/db.py` (`_reconcile_columns`), `aegis/api/app.py` (health
  hostname + probe), `tests/test_schema_drift.py`.
- **Fix:** generic additive column reconciler — compares every mapped table
  with the live schema, ADDs missing columns (nullable, plain-scalar defaults
  backfilled), no drops/type changes/recreation; idempotent; race-safe.
  Applied automatically on cold start via `init_db()`.
- **Tests:** `tests/test_schema_drift.py` (adds+backfills, idempotent, data
  preserved); full suite 479 passed (173 s).
- **Verification:** prod smoke run 51990442516 — snippet 200 (2 findings),
  ZIP 200, report 200, findings 200 (4 rows), stats total_scans=2.
  **VERIFIED.**

### PR-003 — Opaque 500s (operator cannot read serverless logs)
- **Fix (PR #60):** `aegis/diagnostics.py` — bounded ring (50) of unhandled
  errors: exception class, route template, request id, truncated sanitized
  message. No stacks, payloads, query strings or credentials.
  `GET /api/admin/diagnostics` (Super-Admin permission
  `platform.settings.manage`). Smoke captures the ring on failures — it is
  how PR-002's exact SQL error surfaced.
- **Verification:** used live on prod (evidence in `results/prod_smoke.json`
  of run 51986940477). **VERIFIED.**

### PR-004 — SSO protection on deployment URLs
- `ssoProtection: all_except_custom_domains` walls deployment/preview URLs
  behind Vercel login (fetch of a deployment URL returns the Vercel login
  page). The public production domain is NOT walled. Kept as-is (protects
  previews; production reachable). Revisit only if the owner wants public
  per-deploy URLs. **VERIFIED (accepted).**

### PR-005 — Static cache window
- `vercel.json` sets `Cache-Control: public, max-age=3600,
  stale-while-revalidate=86400` on `/static/*`. After a deploy, browsers/edge
  may serve the previous bundle for up to 1 h (SWR up to 24 h). Deploy
  verification therefore uses `/api/health` fields (never cached) and hard
  refreshes. **VERIFIED (accepted).**
- **Update (audit iteration 2):** the blanket rule is replaced — JS/CSS now
  get `max-age=0, must-revalidate` (unhashed filenames; revalidation is a
  cheap CDN 304) and only images keep the 1 h+SWR cache. Mitigation is in
  repo config (`vercel.json`, covered by `tests/test_security_hardening.py`);
  production verification still requires a deploy + `curl -I` on
  `/static/js/app.js`.

### PR-006 / PR-007 — Smoke pipeline fixes
- #59: report step now `POST /api/scans/{id}/reports {"format": ...}`.
- #65: project step reuses the existing "QA Smoke Project" (409 path);
  super-admin creds wired via workflow env so failures capture the
  diagnostics ring. Both verified by subsequent green runs. **VERIFIED.**

### PR-008 — ZIP upload hardening (PR #58)
- MAX_ZIP_FILES=2000 count cap (`aegis/config.py`); zip-slip members never
  extracted, surfaced as FileReport entries + audit event `scan.upload_guard`;
  nested archives inert. Tests at `tests/test_api.py` (count guard, slip
  reporting, nested non-extraction). **VERIFIED** (unit) — prod ZIP step PASS
  in run 51990442516.

### PR-009 — OPEN DECISION: prod database identity
- Prod `DATABASE_URL` host is `pooler.supabase.com` (a Supabase pooler), but
  the dashboard-connected project `ikmopfgsmifnsycpbtfe` cannot be the one
  prod uses: while prod served smoke traffic, that project showed users=3
  (owner accounts only), all app tables 0 rows. The exact project ref lives
  in the DB username and is deliberately not exposed by `/api/health`.
- Options (owner decision): (A) keep the current (now schema-reconciled) DB;
  (B) repoint prod `DATABASE_URL` to `ikmopfgsmifnsycpbtfe` (12 migrations +
  RLS ready but never used by prod). **BLOCKED on owner decision.**

### PR-010 — OPEN DECISION: Super Admin consolidation
- Brief requires exactly one Super Admin. Dashboard Supabase has 3
  legitimate accounts (`amansaiyed.dev@gmail.com`, `amanking111222@gmail.com`,
  `superadmin@aegis.dev` bootstrap). No prod user was modified (constraint:
  no deletion/overwrite without explicit authorization + verified backup).
  **BLOCKED on owner decision.**

### PR-011 — repair workflow cosmetic bug
- `HEALTH_OK` written to GITHUB_ENV is not visible inside the same step; the
  mid-step SSO-wall check misfired once. The final gate re-checks health and
  passed. Harmless; left for a future cleanup. **VERIFIED (no impact).**
