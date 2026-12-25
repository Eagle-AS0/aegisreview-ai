# Docker Setup — AegisReview AI

**Status: IMPLEMENTED; image build + container smoke verified in CI** (`docker` job). Local builds require a Docker daemon (the dev sandbox has none).

## Image

`Dockerfile` (multi-stage, reproducible):

* **Stage 1 (builder):** pinned `python:3.11.11-slim-bookworm`, installs the fully pinned `requirements.txt` into an isolated venv (`/install`).
* **Stage 2 (runtime):** same pinned base, `libpq5` only, **non-root** user `aegis` (uid/gid 10001), `HEALTHCHECK` hitting `/api/health`, `EXPOSE 8000`, artifacts dir `/data/jobs` (mount a volume).
* One image serves **both** roles: API (`CMD` uvicorn) and worker
  (`command: python -m aegis.worker`). No secrets are ever baked in —
  everything arrives at runtime via environment variables. `.dockerignore`
  keeps the context minimal (no `.env`, no state, no docs).

```bash
docker build -t aegisreview:local .
docker run --rm -p 8000:8000 -e SECRET_KEY=change-me aegisreview:local
curl http://localhost:8000/api/health          # → {"status":"ok", ...}
```

## Docker Compose (development & integration)

`docker-compose.yml` mirrors the production roles of each service — nothing
duplicates what Supabase/Vercel provide in production:

| Service | Image | Role | Limits |
|---|---|---|---|
| `api` | built image | FastAPI + SPA, port 8000 | 1 GB / 1 CPU |
| `worker` | same image | `python -m aegis.worker` background scans | 2 GB / 2 CPU |
| `redis` | redis:7.4-alpine | queue + rate limits (AOF persistence, `noeviction`) | 384 MB |
| `db` | postgres:16.6-alpine | source of truth (AOF'd volume) | 1 GB |

Health checks gate startup order (`depends_on: service_healthy`), the job
artifact directory is a shared volume (`jobs-data`), and all secrets come
from `.env` (gitignored; template: `.env.example`).

```bash
cp .env.example .env           # set SECRET_KEY + POSTGRES_PASSWORD at minimum
docker compose up --build      # app on http://localhost:8000
docker compose ps              # all services healthy
docker compose logs -f worker  # watch background scans
docker compose down            # volumes persist (db-data, redis-data)
```

## Verification checklist (executed in CI)

1. `docker build` succeeds (multi-stage, pinned).
2. Container boots with SQLite and passes its own `HEALTHCHECK`.
3. `id -u` inside the container is `10001` (non-root).
4. Engine works in-container: `POST /api/v1/scans/snippet` returns findings.
5. Compose file parses (`yaml.safe_load`) and all four services carry health checks.

The queued pipeline (API + worker + real Redis inside Compose) is exercised by the
`jobs-e2e` CI job against a real Redis service; locally it runs inside `docker compose`.
