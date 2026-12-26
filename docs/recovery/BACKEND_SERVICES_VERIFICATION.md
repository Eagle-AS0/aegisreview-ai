# Backend Services Verification — Phase 12 (2026-12-26)

Service-by-service verification of every backend surface, with the evidence
class used. Evidence keys: **S** = prod smoke run 51990442516 (live prod),
**T** = automated tests (479 passed, 2026-12-26), **C** = code inspection at
HEAD (merged through PR #66).

| Service | Surface | Evidence | Result |
|---------|---------|----------|--------|
| Auth (first-party) | register/login/refresh/logout, duplicate signup 409, password rules | S (login, 409), T (test_api, test_auth_flows) | verified |
| Auth (OAuth) | Google Sign-In via GIS/FedCM; profile provisioning tied to auth user id; idempotent; incomplete-profile recovery | T (test_auth_flows, test_api_product), PR #44 | verified (tests) |
| User/profile | profile read/update, role from server (never browser) | S (profile 200 role=user), T | verified |
| Project service | create/list; idempotent reuse path exercised on prod | S (project_create) | verified |
| Scanning engine | snippet scan; rules=53, engine 2.0.0; findings persisted with provenance | S (snippet 200, findings=2; findings endpoint rows=4), T | verified |
| Upload/ZIP service | size caps (5 MB file, ×10 zip, 25 MB/member, 2000 files), zip-slip blocked+reported+audited, nested archives inert, uploads never executed | T (test_api ZIP suite incl. 3 new guards), S (zip 200) | verified |
| Reporting | POST /api/scans/{id}/reports (HTML/PDF class report) | S (200, HTML returned) | verified |
| Findings/triage | list findings; verification_state provenance ("automated" default; human states only via developer review) | S (200 rows=4), T, C | verified (after PR-002 repair) |
| AI service | disabled-by-default platform toggle; BYOK isolation (per-user keys) | T (test_byok_ai_provider, test_platform), C; prod ai_enabled=false | verified (tests) |
| Developer workflow | assigned reviews only; no cross-user project access | T (test_rbac_matrix, test_super_admin_rbac), C | verified (tests) |
| Communication | support tickets; chat attachments bucket config | T; Supabase storage buckets verified via connector | verified (tests) |
| Admin/settings | platform settings; super-admin bootstrap from env; admin diagnostics ring (no stacks/payloads) | T (test_platform), S (diagnostics captured live prod error) | verified |
| Background jobs | enabled only when Redis present; queue depths in health | S (background_jobs.enabled=false, honest) | verified |
| Observability | X-Request-ID on every response; route-template metrics; admin error ring | S (request ids in diagnostics), T | verified |

## Production failure history (now repaired)

1. **Stale build on public domain** — every scan/report call hit a pre-#52
   bundle (404 on findings; old code paths 500). Root cause PR-001 (domain
   pin), repaired by domain re-bind, verified by smoke 51990442516.
2. **Schema drift** — `findings.verification_state` missing on the prod DB →
   all inserts 500. Root cause PR-002, repaired by the additive reconciler on
   cold start, verified by the same smoke run (snippet/zip/report/findings all
   200 with real rows).

## Known limitations (honest)

- Prod Redis disabled: no background job queue in prod; long scans run
  in-request (serverless maxDuration 300 s per vercel.json). Large-repo
  scanning remains bounded by MAX_REPO_MB=25.
- Prod DB identity unresolved (PR-009) — see DATABASE_INTEGRITY_AND_RECONCILIATION.md.
- Load tests executed only against controlled staging (never prod/AI
  services), per standing constraint.
