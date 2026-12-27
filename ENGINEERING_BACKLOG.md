# Engineering Backlog

Prioritized open work. Detail and evidence live in `PROJECT_AUDIT.md`;
completed items move to `IMPLEMENTATION_LOG.md`. Updated 2026-12-27.

## P0 — deployment recovery follow-ups

1. **Land the buildCommand fix everywhere it is needed.** The 256-char
   schema fix (`bash scripts/vercel_build.sh`, 28 chars) is committed
   (`28f6d0d`) on `arena/f62f434b-aegisreview-ai` in **PR #74**; its Vercel
   preview deployment already concluded SUCCESS. Remaining: merge PR #74
   to `main` and let `main` be the only deployment source; retire or
   fast-forward `arena/38483fe4-aegisreview-ai` (its `7985084`/`18027aa`
   still carry the 497-char command and will keep failing validation).
2. **Verify production after merge** — preview is verified green via the
   PR #74 Vercel check (body SSO-walled). After merge, check the production
   deployment logs, confirm `/app` serves `?v=<sha>`-stamped assets and
   security headers, and run
   `BASE=https://aegisreview-ai.vercel.app python scripts/prod_smoke.py`.
   Note: sandbox Vercel CLI cannot reach `api.vercel.com`; use the
   dashboard or the `prod-smoke` workflow.
3. **Widen the Vercel connector/CLI token scope** — project reads are
   currently `Access denied` (teams list empty), blocking dashboard-side
   verification (root directory, framework preset, env var names, SSO).
   Repo-pinned `vercel.json` now overrides the dangerous settings, but
   env/domain state still needs eyes.

## P1 — security & correctness

4. **Strict CSP** — blocked by inline scripts in `aegis/static/admin.html`
   and `aegis/static/superadmin.html`. Move inline JS to files, then ship
   `script-src 'self'` with nonces/hashes. (`aegis/api/app.py` sends the
   frame/object subset today.)
5. **Real client IP** — throttles key on `request.client.host`; behind the
   Vercel proxy that may collapse to the proxy. Trust the platform-set
   `x-real-ip` only in the Vercel runtime. (`aegis/api/app.py::_client_ip`)
6. **Persist ZIP guard notes** — `meta.skipped_files` exists only on the
   immediate upload response; later detail views lose it. Needs storage.
7. **Tokens in `localStorage`** (`aegis/static/js/api.js`) — any XSS becomes
   session theft. Migrate to HttpOnly cookies + CSRF (planned, major).
8. **bcrypt 72-byte truncation** (`aegis/security.py`; schema allows 128
   chars) — enforce a byte ceiling at registration and state it in the UI;
   consider Argon2id.
9. **RLS `FORCE` confirmation** — RLS is enabled on all 29 public tables
   with deny-by-default policies (verified), but `relforcerowsecurity=false`;
   confirm the app's connecting role is least-privilege, not the table owner.
   (Storage owner policies had a separate live bug — `bucket_id` compared
   to the policy name — fixed 2026-12-27 by migration `20261227080227` and
   re-verified; see `IMPLEMENTATION_LOG.md`.) RLS enablement itself was
   re-verified the same day (lint-0013 flag on `projects` did not match
   this DB — 29/29 already enabled); dynamic migration `20261227080558`
   and startup enforcement close the fresh-database gap. `FORCE` remains
   deliberately off (postgres role is BYPASSRLS).

## P2 — maintainability & DX

10. **Split the monolith** — `aegis/api/app.py` (~4,500 lines) into domain
    routers (auth, scans, admin, api-product); `aegis/db.py` next.
11. **Fail-fast DB option** — malformed `DATABASE_URL` silently falls back
    to ephemeral SQLite (`aegis/db.py`); health reports it, but add a
    production fail-fast flag.
12. **Restrict workflow branch pushes** — `commit_to_branch` workflows hold
    `contents: write` and can push to any named branch incl. `main`,
    bypassing PR checks. Restrict branches or require environment approval.
13. **Coverage gate** — CI runs tests without coverage measurement; add
    `pytest-cov` with a floor and add the 256-char Vercel-command assertion
    as a CI-visible check (already in `tests/test_security_hardening.py`).
14. **Split-origin CORS operators** — the `CORS_ORIGINS` default changed
    from `*` to empty; announce in release notes.

## Completed 2026-12-27 — Developer Approval & Permission Management

Shipped on branch `arena/f62f434b-aegisreview-ai` (see IMPLEMENTATION_LOG):
Super-Admin-gated developer onboarding with granular per-user permission
overrides, suspension/revocation lifecycle, audit events, notifications,
and SPA + admin-panel management UI. Production migration
`20261227085423` applied. Follow-up candidates (not blocking): per-developer
permission preset templates; bulk actions in the management table.

## Recovery follow-ups (2026-12-27)
- ⛔ Owner: Vercel env `DATABASE_URL`/`SECRET_KEY`/`SMTP_*`/`GOOGLE_*` + Google console origins (PF-01/02/03/06 in `PRODUCTION_FAILURES.md`); decide canonical Supabase project.
- Post-env-fix: production verification pass (login all roles, Google sign-in, reset mail, scan+PDF) and flip `PRODUCTION_READINESS.md` gates.
- Playwright visual/regression pass (sandbox has no Chrome; jsdom covers behavior).
- Exactly-one-Super-Admin cleanup (3 exist in prod DB; owner decision — PR-010).
- `supabase/config.toml` for CLI parity.
