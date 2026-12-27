# KNOWN LIMITATIONS — AegisReview AI

Honest, current as of 2026-12-27 (v2.6.0, post-recovery Iteration 1). A limitation listed here is *declared*, not hidden; each names the condition that would resolve it.

## Platform / environment

1. **RESOLVED 2026-12-26.** Production now reports `super_admin_exists: true`; the recovery repaired the deployment and database (see `PRODUCTION_RECOVERY_TRACKER.md`). Super-admin account consolidation on the dashboard Supabase project remains an owner decision (PR-010).
2. **`USER_KEY_ENCRYPTION_KEY` is not set in production.** Key encryption falls back to HKDF derived from `SECRET_KEY` — functional and fail-closed, but keys are bound to the platform secret rather than a dedicated key. *Resolution:* owner adds the env var in the Vercel dashboard; no redeploy needed.
3. **No outbound network in the dev sandbox.** A real AI-provider round-trip ("Connected") cannot be demonstrated from the agent environment; provider behaviour is verified against a protocol-accurate double plus the honest `provider_unavailable` path. Production *does* have egress — the owner can see a genuine "Connected" via Test Connection. Never fake a Connected state.
4. **Preview deployments sit behind Vercel SSO** (`all_except_custom_domains`), so preview URLs cannot be verified externally. Production verification must use the public domain. Note: this same setting once pinned the production domain to a stale deployment (tracker PR-001) — fixed by re-bind; `repair-domain.yml` exists if it recurs.
4b. **Production DB (`koidvejsmviqocbkclgr`) is not reachable by the automation's Supabase connector** (403). Direct RLS/migration review is blocked until the owner invites the connected account to that org. App-level verification (smoke + health) is unaffected.

## Product scope

5. **GitHub OAuth repository connection is not implemented.** Public repository fetch (URL → scan) works and is tested; private-repo OAuth requires the owner to register a GitHub OAuth app. ZIP upload remains fully available (as required).
6. **Background job queue is not implemented.** Scans run in-request with hard size caps (`MAX_UPLOAD_MB=5`, `MAX_REPO_MB=25`, decompression-bomb guards). Vercel serverless functions constrain long work; a queue (e.g. cron + worker) is a future architectural addition. Scan analysis is therefore not incremental yet.
7. **Project Intelligence Engine is partial.** Language detection, dependency scanning, file inventory and per-file reports exist; framework identification, entry-point discovery, code-relationship mapping and a persisted project-understanding summary are not built yet (R-9 in DEVELOPMENT_STATUS.md).
8. **Review workspace shows finding-level evidence, not full project browsing.** The assigned Developer sees finding snippets, rule context, and the scan; there is no full source browser. This is deliberate scope for v1 (R-12).
9. **Notifications for review events are not wired.** The `notify()` helper exists and is used for scans/tickets; review lifecycle events do not create notifications yet (R-15).
10. **Reports do not yet render the human-verification provenance.** The data exists on every finding (`verification_state`); exporters/templates need updating (R-11). Until then, reports show triage status (`false-positive`) but not "Verified by Developer".

## Verification boundary

11. **Everything marked `VERIFIED_LOCAL` was proven on a local running server (SQLite + real frontend), not in production.** The human-review flow is VERIFIED_LOCAL only until it is deployed and exercised on the live domain (R-16).
12. **"Clean scan" never means "secure".** UI copy, reports and docs state this; the engine only detects patterns its 53 rules cover.

## Added 2026-12-27 (Iteration 1)

13. **CSP not yet deployed.** Security headers (nosniff/frame/referrer/HSTS) are live; a real Content-Security-Policy needs an inline-script audit first (backlog B-1, report-only rollout planned).
14. **Stale-bundle window is mitigated, not eliminated for unchanged assets.** All served HTML cache-busts with the commit SHA, so every deploy delivers fresh asset URLs immediately; the 1h edge cache only serves identical-content URLs now. Health fields remain the uncached deploy-verification signal.
15. **Rate limiting is per-instance** while prod Redis is disabled (backlog B-10) — documented behavior, single-request abuse still capped by size/scan limits.
16. **vercel.json has hard schema limits** (e.g. buildCommand ≤ 256 chars — discovered 2026-12-27 when an inlined 497-char command blocked all deploys). Build logic therefore lives in `scripts/build_static.sh`; keep vercel.json declarative-only.
17. **Vercel token scope loss (PR-012)** blocks API-level deploy inspection and SSO relaxation; deployment status is verified via the prod smoke fresh-build marker until the owner restores token access or flips Deployment Protection in the dashboard.
