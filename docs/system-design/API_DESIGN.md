# API Design — AegisReview AI

REST under `/api` (session app) and `/api/v1` (metered customer API with
`X-API-Key`). OpenAPI at `/openapi.json`; interactive docs at `/docs`.
Full endpoint inventory: `docs/05-api-reference.md`.

## 1. Request flow (browser → response)

```mermaid
sequenceDiagram
    participant B as Browser SPA
    participant M as Observability middleware
    participant R as Rate limiter (Redis / memory)
    participant A as API route
    participant DB as PostgreSQL
    B->>M: request (Authorization: JWT)
    M->>M: assign X-Request-ID, start timer
    M->>A: dispatch
    A->>A: authN (JWT) + authZ (ROLE_PERMISSIONS / ownership)
    A->>R: hit(bucket, key) when throttled
    R-->>A: allowed / 429
    A->>DB: scoped query (owner / participant / role filters)
    DB-->>A: rows
    A-->>M: JSON + status
    M-->>B: response + X-Request-ID, latency recorded
    Note over M: log line carries route template + status — never tokens, keys or payloads
```

## 2. Conventions

* **Auth:** `Authorization: Bearer <JWT>` (access 12 h, refresh 14 d). Roles
  resolved server-side from the user row; the browser's role string is
  decorative.
* **Authorization:** `require_permission(...)` / role dependencies +
  per-resource ownership checks (`owned_scan`, `owned_project`,
  `may_view`). Non-participants get **404** (existence hidden); insufficient
  role gets **403**.
* **Errors:** `{"detail": "<specific, actionable message>"}` — no stack
  traces, no secrets. 400/422 validation, 401 anon, 403 role, 404
  existence-hidden, 409 invalid state transition, 413/429 limits, 502/503
  provider faults.
* **Idempotency & state:** mutations that move a lifecycle (review statuses,
  ticket close, job transitions) validate the transition server-side and
  answer 409 with an explanation when the move is illegal.
* **Rate limits** (`aegis/ratelimit.py`): Redis INCR/EXPIRE windows in
  production, in-process fallback locally — login 10/60 s, repo scans,
  AI calls, v1 scans per credential.
* **Versioning:** breaking changes go to `/api/v1` version bumps; the
  session API evolves compatibly (additive fields only in responses).

## 3. Background-job contract (when Redis is configured)

```
POST /api/scans/jobs        → 202 {id, status:"queued", ...}   (queued path)
GET  /api/jobs/{id}         → {status: queued|running|completed|dead,
                               scan_id?, attempts, error?, heartbeat_age_s}
GET  /api/jobs              → own jobs, newest first
GET  /api/jobs/status       → {background_jobs: bool, queue: {...}}
```

The SPA checks `/api/jobs/status` once at boot: enabled → uploads of ZIP
projects take the queued path and poll; disabled → the classic inline scan.
`GET /api/jobs/{id}` is owner-or-admin (strangers 404).

## 4. Observability endpoints

* `GET /api/health` — liveness/readiness payload: DB engine, redis state,
  background-jobs queue depths, admin/super-admin existence. Unauthenticated
  (probe-safe), contains no user data.
* `GET /api/metrics` — Prometheus text format (admin/JWT-scoped). Counters:
  `aegis_http_requests_total{method,route,status}`, `aegis_jobs_*`,
  `aegis_process_uptime_seconds`; latency histogram
  `aegis_http_request_duration_seconds{route}`.
