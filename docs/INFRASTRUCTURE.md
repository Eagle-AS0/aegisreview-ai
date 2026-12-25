# Infrastructure — Setup, Status & Troubleshooting

**Round: §16 Production-Grade Infrastructure.** This page is the honest
classification required by the round: every infrastructure feature is marked
with what was actually executed — nothing is called production-ready merely
because a config file exists.

## Status classification (2026-12-24)

| Feature | Status | Evidence |
|---|---|---|
| Dockerfile (multi-stage, non-root, healthcheck, pinned) | **IMPLEMENTED AND TESTED** — build + container smoke run in CI | CI `docker` job: build, own HEALTHCHECK, uid 10001, engine scan in-container |
| `.dockerignore` + reproducible pins | **IMPLEMENTED AND TESTED** | CI build uses it; pins in `requirements*.txt` |
| Docker Compose (api/worker/redis/postgres, health-gated, limits) | **IMPLEMENTED AND TESTED (config)** — full `up` requires a local daemon | compose spec parses; services/volumes/healthchecks verified by schema check; sandbox has no Docker daemon |
| Background jobs: queue, claims, retries, dead-letter, reconcile, retention | **IMPLEMENTED AND TESTED** | `tests/test_background_jobs.py` (10 checks, fakeredis) **+** CI `jobs-e2e` with a **real Redis** service + real worker process |
| Redis client with graceful degradation | **IMPLEMENTED AND TESTED** | unit tests (redis mode + memory fallback); health reports `redis` state |
| Redis-backed rate limiting | **IMPLEMENTED AND TESTED** | unit tests both modes; call-sites wired (login/repo/AI/v1) |
| Job status API + SPA queued-upload flow | **IMPLEMENTED AND TESTED** | API smoke + jsdom harness (`/api/jobs/status`, polling flow code paths) |
| Observability: request IDs, structured JSON logs, latency metrics | **IMPLEMENTED AND TESTED** | middleware in `app.py`; `tests/test_background_jobs.py::test_metrics_render`; `/api/metrics` (admin-only) verified |
| OAuth flow hardening (linking, anti-takeover, CSRF, cancellation) | **IMPLEMENTED AND TESTED** | `tests/test_oauth.py` (14 checks) |
| OAuth live E2E (real Google/GitHub logins) | **BLOCKED** — requires owner-created client credentials | `docs/OAUTH_CONFIGURATION.md` runbook ready; buttons stay hidden until configured |
| RBAC matrix as CI gate | **IMPLEMENTED AND TESTED** | `tests/test_rbac_matrix.py` (12 checks) |
| Terraform modules + 3 environments | **IMPLEMENTED BUT NOT DEPLOYED / CONFIGURED BUT NOT VERIFIED** — syntax validated in CI (fmt+validate); no cloud credentials ever used | CI `terraform` job; `deploy/terraform/README.md` |
| Kubernetes manifests (+HPA, NetworkPolicy, probes, rolling) | **IMPLEMENTED BUT NOT DEPLOYED** — `kubeconform -strict` in CI; no cluster runs this | CI `kubernetes` job; `deploy/kubernetes/README.md` |
| Staging environment | **PLANNED** | Terraform env skeleton + docs |
| Sentry/external error tracking | **PLANNED** | in-app error counters + audit logs cover current needs |
| mypy across the codebase | **PLANNED** | lint gates F/E9 (real errors) today |

## Setup order (for a new deployment)

1. `cp .env.example .env` → fill `SECRET_KEY`, `SUPER_ADMIN_*`, `POSTGRES_PASSWORD` (docs/ENVIRONMENT_VARIABLES.md).
2. Provision Redis (Upstash via Terraform or any TLS Redis) → set `REDIS_URL`.
3. Deploy: Vercel (Git integration, production) **or** `docker compose up --build` **or** `kubectl apply -f deploy/kubernetes/`.
4. If queued mode: start workers (`python -m aegis.worker` / compose `worker` / K8s worker Deployment).
5. Verify: `/api/health` (`redis: ok`, `background_jobs.enabled: true`), upload a ZIP, watch it complete, `/api/metrics`.

## Troubleshooting (infrastructure-specific)

| Symptom | Likely cause | Fix |
|---|---|---|
| `/api/health` shows `redis: "error"` | Redis unreachable / bad `REDIS_URL` | check connectivity from the app tier; app keeps working inline meanwhile |
| Uploads return 409 on `POST /api/scans/jobs` | queued mode not enabled | set `REDIS_URL` + start a worker; the SPA silently uses inline mode |
| Jobs stuck `queued` | no worker running, or worker can't reach Redis/DB | start `python -m aegis.worker`; check its log line "Redis is not available" |
| Jobs stuck `running` | worker died mid-scan | reconcile requeues after `JOB_STALE_SECONDS`; or start a worker to trigger reconcile immediately |
| Jobs keep dying with `scan artifact is missing` | shared volume missing between API and worker | mount the same `JOBS_DATA_DIR` volume on both (compose does; K8s uses the PVC) |
| 429s on login in dev | failed-login limiter window | wait 60 s or restart the API (memory fallback); Redis mode self-expires |
| Terraform validate fails in CI | HCL syntax/typo — CI names the file | fix locally; never `apply` without a reviewed plan + remote state |
| kubeconform complains about the PVC access mode | RWX needs a storage class that supports it | use RWO with 1 replica, or a RWX-capable class |
| OAuth buttons missing on /login | providers unconfigured (by design) | set the client env vars per docs/OAUTH_CONFIGURATION.md, redeploy |

## Round summary

* New code: `aegis/redis_client.py`, `aegis/ratelimit.py`, `aegis/jobs.py`,
  `aegis/worker.py`, `aegis/metrics.py`, `scan_jobs` model, 5 new API routes,
  observability middleware, SPA queued-upload flow.
* New tests: `tests/test_background_jobs.py` (10), `tests/test_oauth.py` (14),
  `tests/test_rbac_matrix.py` (12), CI E2E `tests/e2e_jobs.py`, CI UI harness
  `tests/ui/` (seed + app E2E + ui23 + console).
* New infra: `Dockerfile`, `.dockerignore`, `docker-compose.yml`,
  `deploy/kubernetes/` (8 manifests), `deploy/terraform/` (2 modules × 3 envs).
