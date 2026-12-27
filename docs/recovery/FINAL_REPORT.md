# Final Report — Production Recovery, Backend Repair, Database Reconciliation & Complete QA

Date: 2026-12-26 · HEAD: PR #66 on `main` · All claims carry run IDs, file
paths or command output. The question list follows the brief's mandated
answer areas; answers cite evidence, never assumptions.

## Q1. Is production healthy right now?
Yes, verified. `GET /api/health` on the public domain (18:33Z):
`status=ok`, `database_engine=postgresql`, `database_fallback=false`,
`super_admin_exists=true`, `database_host_domain=pooler.supabase.com`,
`schema_probe=ok`, `redis=disabled`, `background_jobs.enabled=false`.

## Q2. Was production serving the latest code?
**It was not — and this was the central blocker.** Root cause PR-001: with
`ssoProtection=all_except_custom_domains`, Vercel stopped auto-aliasing the
default production domain, so `aegisreview-ai.vercel.app` stayed pinned to
an old deployment while every merge still deployed READY (evidence:
`results/vercel_diagnosis.txt` — newest production deployment's alias list
lacked the public domain; 78 READY deployments on record). Fixed by domain
re-bind (repair run 51989214864, `results/domain_repair.txt`).

## Q3. What caused the 500s on scans/reports, and is it fixed?
Two independent causes, both fixed and verified:
1. stale build (Q2) — old code paths;
2. **schema drift**: prod DB `findings` table lacked `verification_state`
   → `UndefinedColumn` on every insert. Captured verbatim by the new admin
   diagnostics ring (PR-003), fixed by the additive reconciler
   (`aegis/db.py::_reconcile_columns`, PR #66): missing columns added
   nullable with scalar defaults backfilled; no drops/recreation/resets.

## Q4. What does the production E2E show?
Run **51990442516** (`results/prod_smoke.json`): **10/10 PASS** — health;
QA-account login; duplicate signup 409; profile 200 role=user; project
(idempotent reuse); snippet scan 200 findings=2; ZIP upload 200 files=2;
report 200 (HTML); findings 200 rows=4; stats 200 total_scans=2
(critical=2, high=2). Previous run 51986940477 (same journey pre-repair)
shows 5 FAILs with committed evidence — the before/after pair is the
verification.

## Q5. How many tests pass? Any weakened gates?
**479 passed** (2026-12-26, 173 s), ruff clean. Gates unchanged or
strengthened (+3 drift regressions, +3 ZIP guard tests in #58). No gate was
relaxed for speed (§21 constraint honored; CI main run 51937167303 green).

## Q6. Is the ZIP upload path safe end-to-end?
Yes (tests + prod pass): 5 MB file / ×10 zip / 25 MB per member / 2000-file
count caps; zip-slip members never extracted and reported as FileReport
entries with audit event `scan.upload_guard`; nested archives inert;
uploaded code never executed.

## Q7. Which database does production actually use, and how does it relate to Supabase?
Prod uses **Supabase project `koidvejsmviqocbkclgr`** via the pooler
(`pooler.supabase.com`) — owner-confirmed from the dashboard on 2026-12-27
(the automation's Supabase account has no access to it, which is why it
stayed unidentified during the investigation; PR-009 closed by owner
decision: keep as prod). The owner visually confirmed the post-repair state
there: reconciler-added columns + the QA smoke rows, exactly as documented.
Prod DB is schema-reconciled to the models. The dashboard-connected project
`ikmopfgsmifnsycpbtfe` (12 migrations, 29 RLS tables, 4 buckets) is now a
staging/unused asset, untouched.

## Q8. What about auth↔profile sync, OAuth, duplicate signups?
First-party auth verified on prod (login, 409 on duplicate). Profiles are
tied to the auth user id, provisioned idempotently; Google Sign-In (GIS/
FedCM) implemented in PR #44; incomplete-profile recovery covered by
`test_auth_flows`. RLS enabled on 29/29 dashboard tables; no weakening.

## Q9. Are roles isolated and server-enforced?
Yes — JWT + DB roles + permission rows; browser roles never trusted.
RBAC matrix (12) + super-admin RBAC (32) tests green. Developer access
requires approval; cross-user project access denied; Support is
ticket-scoped only. Open item: three legitimate Super Admin accounts exist
on the dashboard DB (PR-010) — **not modified** without authorization.

## Q10. Were any prod users, data or roles changed during recovery?
No resets, no deletions, no overwrites, no new Super Admins. Only additive
schema changes (new nullable columns + default backfill). QA probe account
`qa-probe@aegis.dev` was created by the smoke itself (never uses owner
personal data).

## Q11. Can operators see failures now (no more opaque 500s)?
Yes: every response carries `X-Request-ID`; structured error envelopes;
Super-Admin-only diagnostics ring (`/api/admin/diagnostics`) storing
exception class + route + request id + sanitized truncated message. It
captured the exact prod SQL error that identified PR-002.

## Q12. What did this phase change in the repo?
PRs #58 (ZIP hardening + smoke pipeline), #59 (smoke route fix),
#60 (diagnostics ring + health provenance), #61–#64 (deployment diagnosis),
#65 (domain repair workflow + smoke diagnostics capture), #66 (schema
reconciler + drift tests). Workflows: `prod-smoke.yml`, `diagnose-vercel.yml`,
`repair-domain.yml`. Evidence files: `results/prod_smoke.json`,
`results/vercel_diagnosis.txt`, `results/domain_repair.txt`.

## Q13. What is still open?
1. **PR-010** (owner decision): Super Admin consolidation 3→1 on the
   dashboard project (requires explicit authorization + verified backup).
   *(PR-009 resolved 2026-12-27: prod DB `koidvejsmviqocbkclgr` kept — owner
   decision.)*
2. Direct SQL review (RLS/migrations) of `koidvejsmviqocbkclgr` — needs
   Supabase connector access to that project/org.
3. Accepted, documented: static cache window (PR-005), SSO-walled preview
   URLs (PR-004), repair-workflow cosmetic GITHUB_ENV quirk (PR-011).
4. UI pixel-level state re-capture (last full screenshot pass = PR #51;
   API/data paths all verified by smoke).

## Q14. Would a fresh deploy of main behave correctly now?
Yes — the pipeline is self-healing where it matters: every merge deploys
(78 READY deployments), the domain re-bind persists, and cold-start
`init_db()` reconciles schema drift automatically. The standing protocol
(health-field check on the public domain + prod smoke with committed
evidence) guards against a repeat of "green ≠ live"; the verification
workflows are committed and re-runnable.
