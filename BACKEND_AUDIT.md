# BACKEND AUDIT (2026-12-27)

Scope: all 136 `/api` routes (`APPLICATION_ROUTE_INVENTORY.md`), auth
dependencies, error honesty, and core-product persistence. Method: code
inspection + grep sweeps + live HTTP exercises against a booted server.

## 1. Fake/silent-success sweep — clean

- `grep -rn "TODO|FIXME|mock|fake|NotImplemented" aegis/**/*.py` → no mock
  data paths, no stub endpoints; the only hits are honest comments
  ("no fake capability", engine placeholder-secret detection).
- Silent `except: pass` in write paths: only 3, all justified —
  verify-mail best-effort (resend endpoint is the recovery path),
  Apple secret generation → "not configured", OAuth callback generic
  failure redirect (never leaks internals; user sees the error).
- Mail flows raise/answer honestly when SMTP is unconfigured
  (`mail.py` docstring contract) — never pretend-sent.

## 2. AuthN/Z hygiene

- Every `/api/admin/*` handler uses `admin_permission(...)` (admin tier +
  permission, resolved from the DB row per request); Super-Admin-only
  surfaces use `SuperAdminUser`. The browser-supplied role is never read.
- Login: throttled per (IP,email), timing-uniform (dummy bcrypt),
  generic 401. Register: role tampering → 422 (schema), self-registration
  can only yield USER (+pending developer application).
- **New:** auth writes 503 when the DB engine is on ephemeral fallback
  (`require_real_db`) — prevents phantom accounts during PF-01-class
  incidents.

## 3. Core product verified over real HTTP (16/16)

register → create project (persisted) → snippet scan (findings with
severity/file/line/title) → scan detail → `POST /reports` returns real
`%PDF` bytes + history row → ZIP multipart upload scan with findings →
second user denied (403/404) and doesn't see the project. Jobs/snippet/CI
paths share the same engine; ZIP extraction is bounded (file count, total
bytes, traversal-safe) per Iteration-1 hardening.

Notes on contracts (for integrators):
- `POST /api/scans/{id}/reports` returns the file **bytes directly**
  (Content-Disposition attachment) and records history — not JSON.
- `POST /api/scans/upload` requires multipart field `file`.
- Snippet scans by anonymous callers are not persisted (id empty) by design.

## 4. Performance observations

- Admin user list capped (`limit=500`); reports capped (100); findings
  endpoints paginated by limit params.
- `/api/health` runs two cheap probes + queue depth; fine.
- No N+1 hot spots found in audited paths; representative list endpoints
  are single queries. Redis remains optional (in-memory fallback locally);
  serverless production runs inline scans — acceptable at current scale.
- Bundle: SPA is a few large vanilla JS files loaded same-origin with
  fingerprint-busted URLs; no build step to minify (noted as future polish,
  not a correctness issue).

## 5. Known limitations (honest)

- Google/GitHub/Microsoft/Apple OAuth are code-complete but production
  verification needs user-side provider configuration (PF-06).
- AI reviews require per-user BYOK keys; static analysis is the default.
- Email delivery depends on user-configured SMTP (PF-03).
