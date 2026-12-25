# Scanning Pipeline — AegisReview AI

## 1. Project upload → scan pipeline (end to end)

```mermaid
flowchart TB
    U["User uploads / pastes / points at a repo"] --> API
    subgraph API["API (in-request)"]
        V["Validation<br/>size caps, zip-slip guard, language"]
        D["Persist artifact?"]
        Q{"Redis<br/>configured?"}
    end
    V --> D
    D -->|"no (inline mode)"| ENG
    D -->|"yes (queued mode)"| JQ["scan_jobs row (DB, source of truth)<br/>+ LPUSH aegis:jobs:queue"]
    JQ --> W
    subgraph Worker["Background worker"]
        W["BRPOP → claim (SET NX lock)<br/>heartbeat → scan → persist"]
        RT["retry ZSET<br/>backoff 30s·2^n, max 3 attempts"]
        RC["reconcile: stale heartbeats +<br/>lost queue entries → requeue"]
    end
    JQ --> W
    W --> ENG["Scan engine<br/>mask comments/strings → 53 rules → taint trace → score"]
    ENG --> RES[("findings + score persisted in PostgreSQL")]
    W --> ST["job completed (+scan_id)<br/>UI polls /api/jobs/{id} → opens result"]
    W -- "fail (attempts left)" --> RT -- "due" --> JQ
    W -- "fail (no attempts left)" --> DEAD["status = dead<br/>kept for admin inspection"]
    RC -.-> JQ
```

## 2. Modes

| Mode | When | Path |
|---|---|---|
| **Inline** (default, Vercel) | `REDIS_URL` unset | upload → validate → `scan_path()` in-request → persist → return scan detail. Exactly the pre-existing behaviour; still the production path. |
| **Queued** (self-hosted / long scans) | `REDIS_URL` set + worker running | upload → 202 job → Redis queue → worker scans → DB → user polls `/api/jobs/{id}`. The SPA switches automatically from `/api/jobs/status`. |

**Redis never holds the truth.** A Redis restart loses at most queue entries —
the worker's `reconcile()` re-queues every `queued` row and recovers stale
`running` rows (heartbeat age > `JOB_STALE_SECONDS`). Duplicates are
prevented by the atomic claim (`SET NX EX` + DB status check); retries use a
ZSET schedule with exponential backoff; exhausted attempts land in `dead`
for admin inspection; artifacts are deleted on completion and jobs pruned
after `JOB_RETENTION_DAYS`.

## 3. Engine internals (deterministic)

1. **Masking** — comments and string literals masked so rules see structure, not prose.
2. **Rule matching** — 53 declarative rules across 22 languages (`AEGIS-*`, dependency findings `AEGIS-DEPS-001/002` from `engine/deps.py`).
3. **Taint tracing** — untrusted source → dangerous sink confirmed with real line evidence; confirmed vs potential separated by confidence.
4. **Scoring** — severity × confidence → 0–100 risk score, grade, release verdict (CI gate: `max-critical 0`, `min-score 80`).
5. **Persistence** — findings carry stable fingerprints, `source`/`source_label` (Static scanner / Dependency analysis) and `verification_state`.
6. **Reports** — HTML/MD/JSON/SARIF 2.1.0/PDF re-exportable from stored rows.

## 4. Error handling and recovery flow

```mermaid
flowchart TB
    E0["Failure during pipeline"] --> C{"Where?"}
    C -->|"upload validation"| E1["413/422/400 with specific reason<br/>artifact deleted, no job row kept"]
    C -->|"scan rule crash"| E2["job fail(retry=True)<br/>error recorded on the row"]
    C -->|"worker crash mid-job"| E3["heartbeat stops aging →<br/>reconcile requeues after JOB_STALE_SECONDS"]
    C -->|"Redis down (queue mode)"| E4["enqueue degrades to inline<br/>API stays available (health shows redis state)"]
    C -->|"DB unreachable"| E5["health reports DB state;<br/>rate limiter falls back to memory"]
    C -->|"AI provider fault"| E6["502/503 with sanitized category;<br/>never blocks rule-based scanning"]
    E2 --> RT["retry ZSET → backoff → retry or dead"]
    E3 --> RT
    E4 --> OK["user gets results via inline path"]
    RT --> OK2["job completes or lands dead with reason"]
    E5 --> OK3["requests resume; counters re-window"]
```

Recovery invariants: no job is lost (DB rows are the record), no job runs
twice (claim lock + status check), no artifact outlives completion, every
failure lands somewhere a human can see (job row `error`, worker log,
metrics counters).
