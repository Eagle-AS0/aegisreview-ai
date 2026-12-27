# ENGINEERING BACKLOG — AegisReview AI

Prioritized, actionable backlog. Each item: impact, effort, owner-decision
flag, acceptance criteria. Sources: `PROJECT_AUDIT.md`,
`PRODUCTION_RECOVERY_TRACKER.md`, KNOWN_LIMITATIONS.

## P1 — High impact

| # | Item | Notes / acceptance criteria |
|---|------|------------------------------|
| B-1 | **Content-Security-Policy rollout** | Audit inline `<script>`/`<style>` + event handlers in landing/index/admin/superadmin/404; move to nonces or hashes; ship `report-only` first, then enforce. Accept: CSP header in prod, zero console violations on all 5 shells, tests assert header presence. |
| B-2 | **Report provenance rendering (R-11)** | Reports/exporters show `verification_state` provenance ("Verified by <developer> on <date>" vs "automated"). Data exists on findings. Accept: HTML+PDF reports include a provenance section; unit test on exporter output. |
| B-3 | **Prod RLS/migration review of `koidvejsmviqocbkclgr`** | BLOCKED externally: needs Supabase connector access to that org. Accept: documented RLS policy inventory + migration list in `docs/recovery/DATABASE_INTEGRITY_AND_RECONCILIATION.md`. |

## P2 — Medium

| # | Item | Notes |
|---|------|-------|
| B-4 | Review-event notifications (R-15) | `notify()` exists; wire review.assigned/verdict/completed. Accept: notifications created + listed; tests. |
| B-5 | GitHub OAuth private-repo scanning | Owner must register an OAuth app first (R-8). Public repo fetch already works. |
| B-6 | Background job queue for large scans | Only when Redis enabled; scans are in-request with caps today. Design doc before code. |
| B-7 | Project Intelligence completion (R-9) | Framework identification, entry-point discovery, relationship mapping. |
| B-8 | A11y pass on SPA shells | Keyboard nav, focus rings, aria labels on the 5 shells; contrast audit. |
| B-9 | Screenshot pipeline refresh | Last full capture = PR #51; re-run capture workflow on current main to validate 7 UI states visually. |

## P3 — Low / polish

| # | Item | Notes |
|---|------|-------|
| B-10 | Rate-limit hardening for multi-instance | Prod Redis disabled → per-instance limiter; document behavior, consider DB-backed counter for auth endpoints. |
| B-11 | `repair-domain.yml` GITHUB_ENV quirk | FIXED in Iteration 1 (tmp flag file). Remove this row next audit. |
| B-12 | findings route response shape docs | `docs/05-api-reference.md` refresh for findings/report/diagnostics endpoints. |

## Owner decisions (not engineering tasks)

- **PR-010:** Super Admin consolidation 3→1 on dashboard project — requires
  explicit authorization + verified backup; untouched until decided.

## Done (recent, see IMPLEMENTATION_LOG.md)

- Iteration 1: security headers, asset cache-busting, PR-011 fix, backlog
  system created.
- Recovery phase: domain re-bind repair, schema reconciler, diagnostics
  ring, smoke pipeline, ZIP hardening (PRs #58–#68).
