# Load-test report — controlled staging runs

**Environment:** GitHub Actions runner (`ubuntu-latest`), ephemeral staging:
the FastAPI app (2 uvicorn workers) against **real PostgreSQL 16** and
**real Redis 7** service containers. The application under test is the
commit under test; the database is seeded through the public API (12
projects / 60 snippet scans). **Production was never touched; no
third-party AI provider was called.**

**Tool:** k6 (`scripts/loadtest/k6-smoke.js`), three scenarios per run:

| Scenario | Shape |
|---|---|
| `baseline` | ramp to 5 VUs steady |
| `ramp` | arrival rate 5 → 15 → 15+/s over 50 s |
| `spike` | burst to ≥40 arrivals/s, hold 15 s |

Every iteration = one realistic user session: authenticate, then
`GET /api/stats`, `/api/scans?limit=20`, `/api/projects`,
`/api/findings?limit=200`, `/api/notifications`, then a CPU-bound snippet
scan through the deterministic engine (no network dependencies).

## Run #2 (final) — per-VU session tokens — run 51936237894

Thresholds: `http_req_failed < 5%` · stats p95 < 1 s · snippet-scan p95 <
3 s — **all passed** (workflow exit 0).

| Metric | Result |
|---|---|
| Total requests | **9,854** |
| Throughput | **87.85 req/s** sustained across the 140-VU ceiling |
| Failed requests | **0** (`failed_ratio 0.0000`) |
| Checks passed | **9,854 / 9,854 (100%)** |
| Overall latency | **p50 9 ms · p95 66 ms · max 1.7 s** |
| `GET /api/stats` | med 10.5 ms · **p95 56.2 ms** · max 668 ms |
| `POST /api/scans/snippet` (engine) | med 13.2 ms · **p95 70.2 ms** · max 991 ms |
| Iterations (full sessions) | 1,619 (14.4 sessions/s) |

Interpretation: with the session model corrected (below), the staging
instance sustained **~88 req/s with zero errors and 9 ms median** on a
single modest runner — the three optimized read paths (stats, projects,
findings) all sit under ~60 ms at p95 even while spike traffic runs. The
p95 tail (66 ms) is dominated by spike-phase queueing; the 1.7 s max
corresponds to the burst onset.

## Run #1 — 51935822494 — the instructive failure

Run #1 executed the same scenarios but performed a **fresh bcrypt login on
every iteration**. Result: 6,069 requests, 0 failed, 100% checks, overall
p50 110 ms — but `GET /api/stats` p95 2.85 s crossed its 1 s threshold.
Root cause: bcrypt is deliberately expensive (~275 ms single-user), and
forcing ~40–60 logins/s saturated the runner CPU, starving every endpoint.
Real browsers log in once per session; the model was wrong, not the app.
Fix: per-VU JWT cache (`scripts/loadtest/k6-smoke.js`), run #2 above.
Both runs are kept as evidence: a micro-benchmark that stresses the
security boundary instead of the product will misattribute the bottleneck.

## Local ramp (sandbox, single process, SQLite) — `scripts/loadtest/ramp_local.py`

| Phase | Sessions × conc | Errors | `/api/stats` p50 | `/api/findings` p50 | snippet scan p50 |
|---|---|---|---|---|---|
| steady | 30 × 10 | **0** | 42.9 ms | 43.9 ms | 78.1 ms |
| concurrent | 60 × 25 | **0** | 170.6 ms | 201.0 ms | 192.9 ms |
| spike | 120 × 60 | **0** | 2.3 s* | 452.1 ms | 476.0 ms |

\* SQLite write-lock contention under 60 concurrent bcrypt logins (this
ramp also logs in per session at high concurrency); on the CI Postgres
staging the same shape holds zero errors. Included for shape-comparison,
not as a production claim.

## Infrastructure limits found (honest)

1. **CPU-bound security boundary:** bcrypt cost dominates any high-rate
   authentication load. Mitigations are product decisions (login rate
   limiting — already present via `ratelimit.py` buckets; optional
   session-lifetime extension), not "optimize bcrypt".
2. **Single-runner ceiling:** these numbers are one modest CI runner (2
   workers, one CPU shared with Postgres/Redis containers). They
   demonstrate correct behavior under stress and zero-error degradation,
   **not** a production capacity number. Vercel's serverless tier scales
   horizontally per request; worker tier scales by adding consumers.
3. **Not tested here** (and explicitly out of scope): multi-node Redis
   failover, Postgres failover, and third-party AI-provider timeouts — the
   first two are managed-service concerns (Supabase/Upstash), the third is
   exercised in the BYOK test-suite with simulated provider failure
   (`tests/test_byok_ai_provider.py`), not against real providers.

## Reproducing

```
gh workflow run loadtest.yml -f commit_to_branch=<branch>   # CI staging run
BASE=http://127.0.0.1:8123 k6 run scripts/loadtest/k6-smoke.js
python scripts/loadtest/ramp_local.py http://127.0.0.1:8123
```

Raw artifacts of run #2 are committed under `results/`
(`summary.json`, `k6-summary.json`, `k6-output.txt`, `health.json`).
