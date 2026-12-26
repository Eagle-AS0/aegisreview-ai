# Test Evidence — Phase 12 (2026-12-26)

## Suite status

- **479 passed** (full pytest run, 2026-12-26, 173 s), ruff clean.
- Growth this phase: 476 → 479 (+3 schema-drift regressions).
- Suite covers: API surface (`test_api`), platform/admin (`test_platform`,
  `test_platform_upgrade`), RBAC (`test_rbac_matrix` 12,
  `test_super_admin_rbac` 32), auth flows incl. OAuth (`test_auth_flows`),
  database integrity (`test_database`), BYOK AI (`test_byok_ai_provider`),
  background jobs, repofetch, SEO, product flows (`test_api_product`),
  schema drift (`test_schema_drift`).

## Production smoke (the real E2E: signup → … → report, on prod)

| Run | Date | Result | Notes |
|-----|------|--------|-------|
| 51986498556 | 12-26 17:57Z | FAIL | wrong report route (fixed #59) |
| 51986940477 | 12-26 18:04Z | 5 FAIL | stale build (PR-001) + drift (PR-002): project 409, snippet/zip/report 500, findings 404, stats 0 — **evidence committed** |
| **51990442516** | **12-26 18:26Z** | **10/10 PASS** | health; QA login; dup 409; profile; project (idempotent reuse); snippet 200 findings=2; ZIP 200 files=2; report 200 HTML; findings 200 rows=4; stats 200 total_scans=2 (critical=2, high=2) |

Failure scenarios covered: duplicate signup 409; ZIP guards (count cap,
zip-slip reporting, nested-archive inertness, 413 oversize); structured
errors with request IDs; admin diagnostics capture on 5xx (proved the SQL
drift on prod).

## CI

- CI on main green: run 51937167303 (§21 pass; PRs #52–#57).
- §21 deliverables: `docs/performance/`, `docs/devops/`, `results/`
  (k6 staging load test: 9854 req, 87.9 req/s, 0 failures, p50 9 ms / p95
  66 ms — staging only, never prod/AI).

## Evidence files (committed)

- `results/prod_smoke.json`, `results/prod_smoke_output.txt`
- `results/vercel_diagnosis.txt`, `results/domain_repair.txt`
- Tracker: `docs/PRODUCTION_RECOVERY_TRACKER.md` (per-issue test pointers)
