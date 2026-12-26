# Optimization report — what was changed, with evidence

Companion to [`PERFORMANCE_AUDIT.md`](PERFORMANCE_AUDIT.md) (bottlenecks and
measurements) and [`LOAD_TEST_REPORT.md`](LOAD_TEST_REPORT.md) (load
behavior). This file lists the concrete code changes and their verified
results.

## 1. Database/API optimizations

### 1.1 `/api/stats` — dashboard aggregates computed in SQL

* **Before:** loaded every scan of the user (unbounded `.all()`) and
  lazy-iterated `scan.findings` per row → `1 + N_scans + N_findings`
  queries.
* **After:** five GROUP BY queries (totals + average + files + severity
  sums; trend as columns-only `LIMIT 30`; triage by status; languages;
  top rules limited to 8).
* **Measured (12 projects / 56 scans / ~450 findings):** 58 → **6 SQL
  queries**, p50 25.6 ms → **8.9 ms**. Response shape unchanged
  (`StatsOut` schema untouched).

### 1.2 `/api/projects` — batched per-project aggregates

* **Before:** `_project_out` ran 3 scalar queries per project (latest scan,
  open findings, scan count) → 3N+1.
* **After:** `_project_aggregates()` runs 3 grouped queries for the whole
  list (COUNT/GROUP BY ×2, latest scan via `MAX(created_at)` subquery
  join). Single-project callers keep the original per-project path.
* **Measured:** 38 → **5 SQL queries**, p50 15.2 ms → **8.1 ms**.

### 1.3 New `GET /api/findings` — the Findings page in one request

* **Before (frontend):** 30 scan summaries + up to 8 full `ScanDetail`
  responses (~80 KB) to render a 120-row list.
* **After:** one lite query (`FindingLiteOut`: list columns only — no
  why/fix/evidence payloads), limit ≤ 500, optional severity filter, same
  access scoping as scans (owner / assigned developer).
* **Measured:** 9 requests ≈ 80 KB → **1 request ≈ 11 KB**; steady-load
  p50 43.9 ms (see load report).
* Tests: 4 new pytest cases (lite shape, filter+limit, cross-user scoping,
  multi-scan coverage).

### 1.4 Index review — no change required

All FKs used in filters already carry `index=True`; hot columns
(`findings.severity/rule_id/fingerprint/verification_state`,
`scans.created_at`, `scans.project_id/owner_id`) are indexed. The grouped
queries added above resolve through these existing indexes.

## 2. Frontend optimizations

* Findings page now performs **1 request** (see 1.3) — the only change to
  runtime behavior; design unchanged.
* Boot sequence audited: 3 calls (`jobsStatus`, `providers`, `me`), all
  cheap; dashboard view already parallelizes 3 calls with `Promise.all`.
* Asset sizes measured: `app.js` 233 KB raw / 53 KB gzip; total gzipped
  JS+CSS ≈ 70 KB; scripts at end of `<body>`; fonts preconnected +
  `display=swap`. No bundler/code-splitting change was made: the expected
  user-visible win did not justify destabilizing a hand-rolled SPA —
  documented as a deliberate non-change, not an oversight.

## 3. Load testing & monitoring infrastructure (new)

* `scripts/loadtest/k6-smoke.js` — baseline/ramp/spike scenarios with
  thresholds (`http_req_failed < 5%`, stats p95 < 1 s, snippet scan p95 <
  3 s).
* `scripts/loadtest/ramp_local.py` — dependency-free async ramp
  (steady-10x10 / concurrent-25 / spike-60) for any environment.
* `scripts/perf/measure.py` — the reproducible latency/query-count harness
  behind every number in the audit.
* `.github/workflows/loadtest.yml` — ephemeral Postgres+Redis staging,
  k6, machine-readable summary, optional branch-commit of results. Never
  targets production; no third-party AI calls under load.
* `/api/metrics` was already implemented (`aegis/metrics.py`) and is
  verified reachable; monitoring wiring documented in
  [`../devops/MONITORING_ARCHITECTURE.md`](../devops/MONITORING_ARCHITECTURE.md).

## 4. Resilience audit (brief §J) — implemented behaviors verified

| Requirement | Status | Where |
|---|---|---|
| Timeouts on external calls | ✅ | AI provider (`AI_TIMEOUT_SECONDS`), OAuth JWKS/token/userinfo (`timeout=20`), repo clone budget |
| Retry with backoff | ✅ | scan-job retries via Redis ZSET schedule (attempts + delay), reconciliation requeues stale/lost work |
| Circuit-breaker-ish isolation | ✅ | AI suggestions never merge into deterministic verdicts; provider failure = `unavailable` outcome counter, page stays up |
| Health endpoints | ✅ | `/api/health` (DB/Redis/jobs/bootstrap state), `/api/metrics` for scraping |
| Graceful degradation | ✅ | Redis absent → inline scans + per-process rate limits; Postgres fallback flag surfaced in health |
| A failed AI provider must not take down the site | ✅ | BYOK calls are per-user, timed, sanitized-error; no request path blocks on AI |
| A failed scan must not break the dashboard | ✅ | scans are isolated rows; dashboard aggregates are GROUP BY over committed data only |
| Redis outage must not corrupt data | ✅ | DB is the source of truth; Redis holds only queue/retry/lock transients; reconciler re-enqueues after restart |
| Request limits / safe errors | ✅ | documented 401/403/404/422/429 contract; payload caps; rate limiting per bucket |

## 5. Verification

* `pytest`: **474 passed** (470 pre-existing + 4 new).
* `ruff check .`: clean.
* UI harnesses: `console_check.js` ✅ · `assert_ui23.js` **23/23** ·
  `assert_app_e2e.js` **23/23**.
* Load ramp: **0 failed requests** across steady/25-concurrent/60-spike
  phases (sandbox, single process, SQLite) — full data in
  [`LOAD_TEST_REPORT.md`](LOAD_TEST_REPORT.md).

## 6. What is *not* claimed

* No production latency or Core-Web-Vitals numbers — production
  observability is scrape-based (`/api/metrics`) + Vercel Analytics; this
  sandbox cannot reach the production URL, and nothing here invents
  figures.
* No "infinitely scalable" claim — the evidence shown is: query counts
  independent of row counts on the three hot paths, zero-error load ramps
  to 60 concurrent sessions, and a worker tier designed for horizontal
  scaling with atomic claims.
