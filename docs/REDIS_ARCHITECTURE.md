# Redis Architecture — background jobs & rate limiting

**Status: IMPLEMENTED AND TESTED.** The complete queue lifecycle (enqueue →
claim → process → retry/backoff → dead-letter → reconcile → retention) is
covered by `tests/test_background_jobs.py` (fakeredis) and — against a **real
Redis** — by the CI `jobs-e2e` job (uvicorn + `python -m aegis.worker` +
redis service container).

## Why Redis is optional by design

AegisReview AI's production runs on Vercel serverless: long-running workers
cannot live there, and a hard Redis dependency would put a new failure mode in
front of the product. So:

* `REDIS_URL` **set** → uploads of ZIP projects become queued jobs; rate
  limits run through Redis (correct across instances).
* `REDIS_URL` **unset** → uploads scan inline (previous behaviour, still the
  Vercel production path); rate limits stay per-process.
* Redis **flaps** → every consumer degrades to the fallback and
  `/api/health` reports `redis: "error"` for monitoring. The product never
  hard-depends on Redis.

## Data structures (all namespaced under `aegis:`)

| Key | Type | Purpose | Lifecycle |
|---|---|---|---|
| `aegis:jobs:queue` | list | FIFO of job ids (`LPUSH` / `BRPOP`) | transient; reconciler rebuilds from DB |
| `aegis:jobs:retry` | zset | retry schedule (score = ready timestamp) | entries removed when moved/done |
| `aegis:jobs:lock:{id}` | string | per-job claim (`SET NX EX`) | TTL = max(60 s, JOB_STALE_SECONDS) |
| `aegis:rl:{bucket}:{key}` | string | rate-limit counters (INCR + EXPIRE window) | auto-expiry |

**The database (`scan_jobs` table) is the permanent source of truth.** Redis
holds only transient state; nothing permanent is ever stored in Redis.

## Job lifecycle guarantees

1. **No job lost on restarts** — worker start (and every 60 s) runs
   `reconcile()`: every DB row `queued` without a queue/retry entry is
   re-pushed; every `running` row with a stale heartbeat is re-queued.
2. **No duplicate processing** — the atomic claim (`SET NX`) plus a DB status
   check means exactly one worker wins; losers skip.
3. **Safe retries** — failures with attempts remaining are rescheduled with
   exponential backoff (`JOB_RETRY_BACKOFF_SECONDS`, 30 s · 2ⁿ); the error is
   recorded on the row.
4. **Timeouts** — jobs have a hard wall-clock budget (`JOB_TIMEOUT_SECONDS`,
   900 s); timing out is a retryable failure.
5. **Crash safety** — SIGTERM drains between jobs; a killed worker's job is
   recovered by heartbeat staleness, not lost.
6. **Dead-letter** — after `JOB_MAX_ATTEMPTS` the row becomes `dead`, keeping
   the last error for admin inspection (`GET /api/jobs/{id}` shows it).
7. **Retention/cleanup** — artifacts are deleted on completion (verified by
   test), and `cleanup()` prunes finished/dead jobs older than
   `JOB_RETENTION_DAYS` (7 d).

## Operating

```bash
python -m aegis.worker           # needs REDIS_URL; exits with guidance if Redis is absent
```

Scale by running more workers (safe: claims are atomic). Observe via
`/api/health → background_jobs {queue, retry_scheduled, running, queued, dead}`
and `/api/metrics → aegis_jobs_*`. Diagnose a stuck job: check `heartbeat_age_s`
in `/api/jobs/{id}` — if it grows past `JOB_STALE_SECONDS` while `running`, the
next reconcile pass re-queues it.
