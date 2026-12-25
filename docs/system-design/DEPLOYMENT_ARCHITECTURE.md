# Deployment Architecture — AegisReview AI

## 1. Production (what actually runs)

```mermaid
flowchart TB
    subgraph User["Users & CI"]
        B["Browser"]
        C["CI / API clients"]
    end

    subgraph Vercel["Vercel (production hosting)"]
        ST["Static SPA + landing pages"]
        F["FastAPI serverless function<br/>(api/index.py entrypoint)"]
        PR["Preview deployments per PR<br/>production on main"]
    end

    subgraph Supabase["Supabase (managed Postgres)"]
        PG[("PostgreSQL<br/>all persistent state")]
    end

    subgraph SelfHost["Optional self-hosted tier (Docker/K8s)"]
        R[("Upstash/managed Redis<br/>TLS, no eviction")]
        WK["Worker fleet<br/>python -m aegis.worker"]
    end

    B --> ST
    B --> F
    C --> F
    F --> PG
    F <-.->|"when REDIS_URL set"| R
    WK <-.-> R
    WK --> PG
    F --> OAuth["OAuth providers"]
    F --> AI["User-owned AI providers"]
```

**Roles of each platform**

* **Vercel** hosts the SPA + serverless API (GitHub integration: preview per
  PR, production on merge to main). Long CPU-bound scans remain inline here —
  which is why the queued mode exists for heavy workloads.
* **Supabase** provides managed PostgreSQL (and the project surface); the app
  connects with a server-only credential from Vercel env vars. Supabase Auth
  is not used for session flows (see AUTHENTICATION_AND_RBAC.md §1).
* **Redis** is *optional* managed infrastructure (Upstash via Terraform, or
  in-cluster). Without it, everything still works: inline scans, in-memory
  rate limits.
* **Workers** run only on the self-hosted tier (Docker Compose or Kubernetes
  manifests in `deploy/`). Vercel serverless functions cannot host
  long-running workers by design.

## 2. Background job processing topology (queued mode)

```mermaid
flowchart LR
    F["API serverless / pods"] -- "LPUSH job_id" --> Q[("aegis:jobs:queue (list)")]
    Q -- "BRPOP" --> W1["worker 1"]
    Q -- "BRPOP" --> W2["worker 2"]
    W1 & W2 -- "SET NX lock" --> L[("aegis:jobs:lock:{id}")]
    W1 & W2 -- "fail → ZADD ready_ts" --> RT[("aegis:jobs:retry (zset)")]
    RT -- "worker moves due entries" --> Q
    W1 & W2 -- "status + heartbeat" --> DB[("scan_jobs table<br/>source of truth")]
    W1 & W2 -- "persist findings" --> DB
```

## 3. CI/CD

```mermaid
flowchart LR
    PR["Pull request"] --> CI["GitHub Actions<br/>lint · tests · jobs-E2E (real Redis)<br/>frontend jsdom · Docker build+smoke<br/>terraform validate · kubeconform"]
    CI -->|"green"| MERGE["Merge to main (squash-free merge)"]
    MERGE --> MAINCI["main CI (same gates)"]
    MAINCI --> VD["Vercel production deploy (Git integration)"]
    VD --> LIVE["fetch_page verification:<br/>/api/health version + landing copy"]
    PR --> PV["Vercel preview deployment per PR"]
```

Rollback: redeploy the previous main commit in Vercel (Git integration keeps
history) — database migrations are additive, so rolling back the app never
requires rolling back the schema. `docs/CICD.md` documents environments,
gates and the rollback runbook.

## 4. Environment separation

| Environment | Where | Data | Gate |
|---|---|---|---|
| Preview | Vercel per-PR URL | throwaway/preview DB creds | CI green on the PR |
| Staging | PLANNED — Vercel branch project (`deploy/terraform/environments/staging`) | seeded copy | same CI gates |
| Production | aegisreview-ai.vercel.app | real data | CI green on main + live health verification |
