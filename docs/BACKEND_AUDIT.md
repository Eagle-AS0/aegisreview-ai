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
