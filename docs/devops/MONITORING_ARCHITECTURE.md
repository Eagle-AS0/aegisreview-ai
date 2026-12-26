# Monitoring architecture — what is measured, where, and how to read it

## Already implemented (verified in this change)

### 1. Prometheus exposition — `GET /api/metrics`

`aegis/metrics.py` (no external dependency) records, in-process:

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `aegis_http_requests_total` | counter | method, route-template, status | Requests per endpoint; route templates collapse object ids so label cardinality stays bounded |
| `aegis_http_errors_total` | counter | method | Exceptions per endpoint |
| `aegis_http_request_duration_seconds` | histogram | method, route-template | Latency buckets 5 ms → 10 s |
| scan job gauges | gauge | status | queued / running / completed / failed / dead, retries |
| `aegis_ai_provider_calls_total` | counter | provider, outcome | ok / unavailable / error |
| Redis state | gauge | — | available / disabled / error |

The output is standard Prometheus text format, so any scraper works:
Prometheus + Grafana, Grafana Cloud Agent, Vercel observability
integrations, or a self-hosted scrape box pointed at the deployment URL.
Secrets are never recorded — labels carry route templates and status codes
only.

### 2. Liveness / state — `GET /api/health`

Returns (measured live): status, app+engine versions, rules count, database
engine (postgresql/sqlite) and fallback flag, Redis state, background-job
queues (`queued / running / retry_scheduled / dead`), `admin_exists` /
`super_admin_exists` bootstrap state. This is the endpoint an external
uptime monitor (Better Uptime, UptimeRobot, Grafana Cloud Synthetic) should
poll — it verifies the app **and its dependencies**, not just a static page.

### 3. Structured access logs

The request middleware logs method/route/status/latency/request-id per
request (LOG_FORMAT=json supported) — Vercel collects function logs, which
is the production-side view of per-request behavior.

## What each alert should watch (recommended, implemented wiring is the scrape)

| Signal | Where | Suggested alert |
|---|---|---|
| 5xx rate | `aegis_http_requests_total{status=~"5.."}` / window | > 1% over 5 min |
| API latency | `aegis_http_request_duration_seconds` p95 | p95 > 1 s sustained 10 min |
| Scan queue depth | job gauge `queued` | growing for > 10 min with no `completed` increase |
| Dead jobs | job gauge `dead` | any increase (each dead job is a scan that permanently failed) |
| Redis health | `aegis_redis_state` | `error` for > 5 min (app degrades but keeps serving) |
| DB fallback | `/api/health` `database_fallback` | `true` (means Postgres unreachable) |
| Worker liveness | worker heartbeat / process | no heartbeat for > `JOB_STALE_SECONDS` |

## Reproducing the metrics locally

```
DATABASE_URL=sqlite:////tmp/m.db SECRET_KEY=m uvicorn aegis.api.app:app --port 8123
curl -s localhost:8123/api/metrics | head
# aegis_http_requests_total{method="GET",route="/api/health",status="200"} N
```

## Deliberately not implemented (honesty section)

* **No always-on APM agent** (Datadog/Sentry performance traces) — adding a
  paid SaaS agent was not required by the brief and cannot be verified from
  this environment; the Prometheus endpoint + structured logs cover the
  listed signal list (RPS, latency, error rates, queue depth, Redis/DB
  health). CPU/memory for the serverless tier is platform-side (Vercel
  observability); for workers, container runtime metrics
  (`docker stats` / kubelet) apply.
* **No synthetic browser monitoring** in CI — Chrome is unavailable in the
  dev sandbox; the existing jsdom harnesses verify rendering correctness,
  not Core Web Vitals. Any Lighthouse-style number must come from a real
  browser run (same environment constraint as the screenshot pipeline).
