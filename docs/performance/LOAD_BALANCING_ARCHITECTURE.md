# Load-balancing architecture — where traffic distribution actually happens

## Decision: platform-managed distribution for the API; no extra load balancer

AegisReview's public API and frontend run on **Vercel serverless**. Vercel
already provides, at the platform level, exactly what a self-managed load
balancer would:

| Requirement (brief §B) | How it is met today |
|---|---|
| Distribute traffic across healthy instances | Every request is an independent serverless invocation; Vercel schedules functions across many isolated instances and routes around failures automatically |
| Health checks / avoid unhealthy instances | Function instances are ephemeral; a failing cold-start or crash surfaces as an invocation error which the platform retries on a fresh instance. `GET /api/health` exposes DB/Redis/job state for *external* monitors (see `../devops/MONITORING_ARCHITECTURE.md`) |
| Instance failure handling | No client-visible session stickiness exists: auth is a stateless JWT; sessions are DB rows. Any instance can serve any request |
| Horizontal scaling | Vercel scales function concurrency automatically; no capacity pre-warming to manage |
| Request timeouts | Function timeout configured per Vercel project (platform-enforced); the slow work that must not block a request is queueable (see below) |
| Traffic spikes | Platform autoscaling + rate limiting (`aegis/ratelimit.py`: Redis-backed fixed-window counters with in-process fallback) |
| Overload prevention | Rate limiting per user/IP buckets; CI-gate endpoint protected; 429 responses are part of the documented error contract |
| Graceful shutdown | Serverless instances are drained by the platform; the self-hosted worker drains on SIGTERM (`aegis/worker.py`) |
| No single point of failure | The SPOF candidates are the external state stores, not the web tier: Postgres (Supabase, managed, HA) and Redis (optional; when absent the app degrades — rate limiting falls back per-process, scans run inline) |

**Why not NGINX/HAProxy/Kubernetes Ingress in front of Vercel?** They would
sit in front of a tier that is already horizontally scaled behind the
platform's global edge, adding a second hop, another SPOF and an ops burden
while violating the project rule of not duplicating what the hosting
platform provides. There is no upstream instance pool for such a proxy to
balance.

## Where real traffic distribution IS required: the worker tier

Background scan workers (`python -m aegis.worker`) run on **self-hosted
infrastructure** (Docker Compose / Kubernetes), not on Vercel. Scaling that
tier is queue-based, not proxy-based:

* Multiple workers are safe by design — job claims are atomic (per-job Redis
  `SET NX EX` lock + DB status check), so N workers can share one queue with
  no coordinator.
* Work distribution = Redis `BRPOP` on the shared queue (each worker takes
  the next job); "load balancing" here means *competing consumers*, which
  needs no VIP, no DNS trickery and no proxy.
* Worker health: `heartbeat_at` column + reconciliation pass — a dead
  worker's `running` jobs are requeued after `JOB_STALE_SECONDS`;
  every `queued` row is re-enqueued if Redis lost entries.
* Dead-letter: jobs exceeding attempts → status `dead` (DB-inspectable).
* Adding capacity = starting more worker processes/containers; removing one
  = SIGTERM (it drains between jobs).
* Kubernetes manifests for running workers as a Deployment with liveness
  probes already live in the repo (validated in CI: "Kubernetes manifests
  valid" job) — the worker tier is horizontally scalable today.

## Traffic flow after this architecture

```
Browser ──▶ Vercel Edge (global, TLS, autoscaled functions)
              │  frontend static + /api/* serverless
              ├──▶ Postgres (Supabase, managed)   ← source of truth
              ├──▶ Redis (optional)               ← queue/rate-limit counters only
              └──▶ scan_jobs rows                 ← picked up by self-hosted workers
                        worker 1 ┐
                        worker 2 ┼── all consume the same Redis queue (competing consumers)
                        worker N ┘
```

## Scaling playbook (what to change when load grows)

1. **Read load on the API**: nothing to do — serverless scales out
   automatically; watch `aegis_http_request_duration_seconds` buckets at
   `/api/metrics`.
2. **Scan volume**: start more workers (they are stateless competitors on
   one queue); prioritization/queue depth is visible via
   `/api/health` `background_jobs` and `/api/metrics` job gauges.
3. **Rate-limit precision**: set `REDIS_URL` so counters are global across
   instances (already implemented; in-memory fallback is per-process).
4. **Database**: Supabase/Postgres is managed; the documented cutover
   runbook (`docs/database/DATABASE_MIGRATIONS.md`) covers sizing/migration.
   All hot queries are indexed; dashboard aggregates are computed in SQL
   (see `PERFORMANCE_AUDIT.md`).

## What this document deliberately does NOT claim

* No benchmark "proving" Vercel can absorb X req/s — that is platform-side
  and measured by Vercel Analytics/observability in production.
* No load balancer was installed in this change; the deliverable is the
  verified architecture decision above plus the worker scaling design that
  was already implemented and CI-tested.
