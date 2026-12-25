# System Architecture — AegisReview AI

> Scope: what every component is responsible for, and how they connect.
> Deployment topology lives in [DEPLOYMENT_ARCHITECTURE.md](DEPLOYMENT_ARCHITECTURE.md).

## 1. High-level system architecture

```mermaid
flowchart TB
    subgraph Clients
        B["Browser SPA<br/>(vanilla JS, aegis/static)"]
        CI["CI pipelines / API clients<br/>(v1 REST + API keys)"]
    end

    subgraph Edge["Vercel edge / reverse proxy"]
        P["Static assets + routing"]
    end

    subgraph App["Application tier"]
        API["FastAPI app (aegis/api/app.py)<br/>140+ routes, RBAC, rate limits"]
        ENG["Scan engine (aegis/engine)<br/>53 deterministic rules, taint tracing"]
        AI["AI adapter (aegis/ai.py, byok.py)<br/>BYOK, fail-closed"]
        W["Background worker (aegis/worker.py)<br/>optional, Redis-backed"]
    end

    subgraph State
        DB[("PostgreSQL / Supabase<br/>users, projects, scans, findings,<br/>reviews, tickets, jobs, audit logs")]
        R[("Redis (optional)<br/>job queue + rate limits")]
    end

    subgraph Providers
        IDP["OAuth identity providers<br/>Google / GitHub / Microsoft / Apple"]
        LLM["User-owned AI providers<br/>OpenAI-compatible endpoints"]
        FORGE["Public forges<br/>GitHub / GitLab / Bitbucket / Codeberg"]
    end

    B --> P --> API
    CI --> API
    API --> ENG
    API --> AI
    API --> DB
    API <--> R
    W <--> R
    W --> ENG
    W --> DB
    API --> IDP
    AI --> LLM
    API --> FORGE
```

## 2. Component responsibilities

| Component | Code | Responsibility | NOT responsible for |
|---|---|---|---|
| SPA | `aegis/static/js/{api,ui,app}.js` | session storage, routing, rendering, polling job status | **any authorization decision** — role comes from the server, buttons hide only for UX |
| API | `aegis/api/app.py` + `aegis/api/oauth.py` | authN/authZ, validation, uploads, RBAC, rate limits, job enqueue, reports | background processing (delegates to worker when Redis is on) |
| Scan engine | `aegis/engine/*` | deterministic rule matching, taint traces, scoring, SARIF/HTML/PDF export | persistence (caller persists), AI |
| AI adapter | `aegis/ai.py`, `aegis/byok.py`, `aegis/providers.py` | user-owned provider calls, Fernet-encrypted keys, fail-closed 503 | ever marking output verified |
| Worker | `aegis/worker.py` | claim → scan → persist → complete; retries, reconciliation | enqueuing (API does that); never the source of truth |
| Redis | `aegis/redis_client.py` | queue list, retry ZSET, per-job locks, rate-limit counters | **job/findings persistence** — DB is the record |
| Database | `aegis/db.py` | all persistent state + additive migrations (`_ensure_schema`) | — |
| Observability | middleware in `app.py`, `aegis/metrics.py` | request IDs, structured logs, Prometheus metrics, health | secrets (never logged) |

## 3. Layer separation (product invariant)

1. **Deterministic engine** — findings born `automated`; same input → same report; runs with no AI and no Redis.
2. **AI (BYOK)** — consent-gated, user's own key, output always "AI suggestion · unverified", never merged into findings.
3. **Human verification** — only the assigned Developer's verdict flips a finding to `human_verified`, attributed with name + time.

Every audit-relevant action (role changes, assignments, ticket responses, job submissions) lands in the `system_logs` audit trail via `log_action()`.

## Further reading

* Request flow → [API_DESIGN.md](API_DESIGN.md)
* Data model → [DATABASE_DESIGN.md](DATABASE_DESIGN.md)
* Auth + RBAC → [AUTHENTICATION_AND_RBAC.md](AUTHENTICATION_AND_RBAC.md)
* Scan pipeline + jobs → [SCANNING_PIPELINE.md](SCANNING_PIPELINE.md)
* AI → [AI_INTEGRATION.md](AI_INTEGRATION.md)
* Chat/notifications → [CHAT_AND_NOTIFICATION_FLOW.md](CHAT_AND_NOTIFICATION_FLOW.md)
* Deployment → [DEPLOYMENT_ARCHITECTURE.md](DEPLOYMENT_ARCHITECTURE.md)
