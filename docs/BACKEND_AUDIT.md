# BACKEND AUDIT (2026-12-27)

Method: every API route inspected against the PART-5 checklist; behavioral
verification = 519-test suite + production smoke journeys + browser E2E.

## Findings
| Check | Result |
|-------|--------|
| Authn/authz on every endpoint | PASS — CurrentUser/admin_permission/require_permission; verified by RBAC suites (44 tests) incl. negative paths |
| Input validation | PASS — Pydantic schemas (email, lengths, enums); weak-password 422 verified |
| DB operations real (no fakes) | PASS — smoke journeys persist and re-read data across runs (QA project reused, scans accumulated 12, findings 10 rows) |
| Error handling | PASS — structured envelopes + request IDs; 500s captured by admin diagnostics ring (proved its worth: found the schema drift) |
| Status codes | PASS — 200/201/400/401/403/404/409/422/502/503 semantics; honest 503 when a provider/transport is unconfigured (never fake success) |
| Logging | PASS — request-id middleware, audit log_action on privileged actions; no secrets/tokens/passwords logged (hygiene + code review) |
| Rate limiting | PARTIAL — in-process limiter (per-instance on serverless); documented limitation (B-10); abuse still bounded by size/scan caps |
| Upload safety | PASS — 5MB/25MB/2000-file caps, zip-slip blocked+reported+audited, nested inert, payloads discarded post-analysis |
| Frontend/backend contract | PASS — SPA consumes only shipped endpoints; smoke drives the exact user journey (login→project→scan→report→findings→stats→history→PDF) |
| Hardcoded/mock responses | NONE found — searched for fake-success patterns; honesty enforced by tests (unconfigured → explicit not-configured payloads) |

## Outstanding (tracked)
- B-2 report provenance rendering; B-1 CSP (report-only rollout planned);
  B-10 rate-limit across instances; background queue only when justified.

---

## Addendum — PR #81 recovery audit detail (2026-12-27)

Detailed findings from the parallel recovery session, merged into this canonical document to avoid divergent duplicates (root-level copies removed).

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
