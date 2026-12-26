# Production Recovery Audit — post-repair verification (2026-12-26)

Evidence-backed audit table. **No "working" claim without evidence.**
Evidence sources: prod smoke run **51990442516** (2026-12-26T18:26Z, all 10
steps PASS, `results/prod_smoke.json`), test suite **479 passed**
(2026-12-26, 173 s), Vercel diagnosis/repair runs 51988836736 /
51989214864, `results/vercel_diagnosis.txt`, `results/domain_repair.txt`.

Prod baseline after repair: `GET /api/health` → `status=ok`,
`database_engine=postgresql`, `database_fallback=false`,
`super_admin_exists=true`, `database_host_domain=pooler.supabase.com`,
`schema_probe=ok`, `redis=disabled`, `background_jobs.enabled=false`.

| Component | Expected | Actual (evidence) | Root cause of prior failure | Status |
|-----------|----------|-------------------|-----------------------------|--------|
| Health endpoint | 200, real DB, no fallback | PASS smoke; fields above | — | VERIFIED |
| Signup / login (first-party) | register → 200; duplicate → 409 | login_probe_account PASS (existing QA account); duplicate_signup 409 | — (worked; earlier FAIL was stale-build artifact) | VERIFIED |
| Profile read/update | 200, role=user | profile_readable PASS | stale build | VERIFIED |
| Project create | created or idempotent reuse | project_create PASS (409 → reused id=81dd175c…) | name collision on re-run (test-side) | VERIFIED |
| Snippet scan | 200 + findings>0 | snippet_scan PASS findings=2 | PR-001 stale build; PR-002 missing column | VERIFIED |
| ZIP upload scan | 200 + per-file results + guards | zip_upload PASS files_scanned=2 findings=2; unit tests for count/slip/nested | PR-001; PR-008 gaps (fixed #58); PR-002 | VERIFIED |
| Report generation | 200, HTML report | report_generate PASS (HTML doc returned) | PR-001; PR-002 (findings unreadable) | VERIFIED |
| Findings endpoint | 200 + rows | findings_endpoint PASS rows=4 | PR-001 (route absent in stale bundle) | VERIFIED |
| Dashboard stats | 200, truthful counts | dashboard_stats PASS total_scans=2, critical=2 high=2 | no scans could persist (PR-002) | VERIFIED |
| Super Admin isolation | exactly one; server-enforced RBAC; no browser-trust | super_admin_exists=true; RBAC tests (test_rbac_matrix, test_super_admin_rbac); **3 legitimate accounts pending consolidation → PR-010 OPEN DECISION** | — | PARTIAL (decision) |
| Developer/Support roles | permission-gated, approval-required | RBAC matrix tests green; developer access requires approval flow (ROLE_PERMISSION_MATRIX.md) | — | VERIFIED (tests) |
| Supabase auth↔profile sync | idempotent profile per auth user; OAuth supported; recovery for incomplete profiles | test_auth_flows/test_api suites green; Google Sign-In #44; prod duplicate-signup 409 path PASS | — | VERIFIED (tests) |
| Database identity/reconciliation | prod DB = intended Supabase project | prod DB is a *different* Supabase project via pooler.supabase.com; schema now reconciled to models; dashboard project unused by prod | historical DATABASE_URL choice | OPEN DECISION (PR-009) |
| Deployment pipeline | every merge → prod serves new code | 78 production deployments READY; domain re-bound; repair workflow committed | PR-001 (SSO blocked auto-alias) | VERIFIED |
| Upload security | count/size/slip/nested guards, never execute uploads | MAX_ZIP_FILES=2000, per-member 25 MB, slip blocked+reported+audited, nested inert (tests) | PR-008 | VERIFIED (tests + prod) |
| Observability | request IDs; structured errors; operator-visible failures | X-Request-ID middleware; admin diagnostics ring captured prod SQL error live | PR-003 | VERIFIED |
| Static assets | fresh bundle after deploy | 1 h cache + SWR (accepted); health used as uncached deploy proof | PR-005 | VERIFIED (accepted) |
| Background jobs | enabled only with Redis | background_jobs.enabled=false (no Redis on prod) | — | VERIFIED (correctly disabled) |
| Performance/CI (§21) | measured, no weakened gates | PRs #52–#57; CI main run 51937167303 green; docs/performance + docs/devops | — | VERIFIED (historical) |
