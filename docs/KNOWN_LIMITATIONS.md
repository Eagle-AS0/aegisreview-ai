# KNOWN LIMITATIONS — AegisReview AI

Honest, current as of v2.3.0 (branch `arena/38483fe4-aegisreview-ai`). A limitation listed here is *declared*, not hidden; each names the condition that would resolve it.

## Platform / environment

1. **Production super-admin bootstrap is incomplete.** `GET /api/health` on the live site reports `super_admin_exists: false` — the live database has no SUPER_ADMIN account because its env vars were never set. *Resolution:* owner sets `SUPER_ADMIN_EMAIL`/`SUPER_ADMIN_PASSWORD` in the Vercel dashboard (or provides the live Postgres URL). Vercel API env-writes from the agent are denied (verified twice); do not retry via API.
2. **`USER_KEY_ENCRYPTION_KEY` is not set in production.** Key encryption falls back to HKDF derived from `SECRET_KEY` — functional and fail-closed, but keys are bound to the platform secret rather than a dedicated key. *Resolution:* owner adds the env var in the Vercel dashboard; no redeploy needed.
3. **No outbound network in the dev sandbox.** A real AI-provider round-trip ("Connected") cannot be demonstrated from the agent environment; provider behaviour is verified against a protocol-accurate double plus the honest `provider_unavailable` path. Production *does* have egress — the owner can see a genuine "Connected" via Test Connection. Never fake a Connected state.
4. **Preview deployments sit behind Vercel SSO** ("Protected Deployment"), so preview URLs cannot be verified externally. Production verification must use the public domain.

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
