# AegisReview AI — Backend (Phase 1: FastAPI + Postgres + Auth)

This replaces the old `backend/app.py` (single-file Flask prototype, no DB,
no auth) with a real backend foundation: FastAPI + SQLAlchemy + Alembic +
PostgreSQL + JWT auth + RBAC, matching the stack you originally planned.

## What's implemented (and actually tested end-to-end)

- **Auth**: register, login, refresh, `/me` — bcrypt password hashing, JWT
  access + refresh tokens
- **Projects**: full CRUD, scoped to the logged-in owner (one user can't see
  or touch another user's projects)
- **RBAC**: `require_admin` dependency; `/admin/users` is admin-only
- **Migrations**: Alembic is wired up and the initial migration
  (`alembic/versions/..._initial_schema.py`) was generated and applied
  against a real Postgres instance
- **Docker**: `docker-compose.yml` + `Dockerfile` for local dev (Postgres +
  backend together)

Every route above was hit with real HTTP requests against a real Postgres
database during development — not just imported and assumed to work. That
included the negative cases too: wrong password (401), duplicate email
(409), missing/invalid token (401), non-admin hitting an admin route (403),
and one user never seeing another user's projects.

One real bug worth knowing about: `passlib==1.7.4` (a common tutorial
choice) is incompatible with `bcrypt>=4.1` and throws at hash time. Rather
than fight version pins on an unmaintained library, this backend calls
`bcrypt` directly in `app/core/security.py` — simpler and one less
dependency.

## Project layout

```
backend/
  app/
    core/       settings (config.py), password hashing + JWT (security.py)
    db/         SQLAlchemy engine/session (session.py), declarative base (base_class.py)
    models/     SQLAlchemy models: User, Project
    schemas/    Pydantic request/response models
    api/
      deps.py       get_current_user / require_admin dependencies
      router.py     aggregates all route modules
      routes/       auth.py, projects.py, admin.py
    main.py     FastAPI app + CORS + /health
  alembic/      migrations
  requirements.txt
  Dockerfile
  docker-compose.yml
  .env.example
```

## Running it locally

**Option A — Docker Compose (recommended, matches your planned deployment):**

```bash
cp .env.example .env      # edit SECRET_KEY at minimum
docker compose up --build
```

This starts Postgres, waits for it to be healthy, runs `alembic upgrade
head`, then starts the API on `http://localhost:8000`. Interactive docs at
`http://localhost:8000/docs`.

**Option B — Local Python, Postgres already running:**

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # point DATABASE_URL at your Postgres
alembic upgrade head
uvicorn app.main:app --reload
```

## Trying it out

```bash
# register
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"full_name":"Aman","email":"aman@example.com","password":"changeme123"}'

# login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"aman@example.com","password":"changeme123"}'
# -> {"access_token": "...", "refresh_token": "...", "token_type": "bearer"}

# use the access token
curl http://localhost:8000/api/v1/auth/me \
  -H "Authorization: Bearer <access_token>"
```

## To make a user an admin (no admin-creation endpoint on purpose)

```sql
UPDATE users SET role = 'admin' WHERE email = 'you@example.com';
```

## What's deliberately NOT in this phase

- OAuth (Google/GitHub login) — layers on top of the same JWT issuing code,
  next phase
- The `Analysis` / `Finding` / `Report` models and the actual code-scanning
  logic — these depend on decisions about the scanning pipeline (Semgrep/
  Bandit/etc., Celery for async jobs) that are their own phase
- Redis / Celery — not needed until analysis jobs need to run async
- Any frontend — this is backend only; your old `frontend/` (vanilla JS)
  still works against the old Flask routes if you need it short-term, but
  it isn't wired to this new API yet

## Suggested next phase

`Analysis` + `Finding` models (linked to `Project`), a `POST
/projects/{id}/analyses` endpoint that kicks off a scan, and — since a scan
takes real time — introducing Celery + Redis so the endpoint returns
immediately and the frontend polls or gets a webhook for completion.
