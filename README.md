# AegisReview AI

A code-review workspace with a React frontend, FastAPI API, PostgreSQL persistence, role-based access, and evidence-backed static security checks.

## Features

- Secure registration/login with bcrypt and short-lived JWT access tokens
- Admin, developer, and user roles; new registrations are always users
- Owner-scoped projects, persisted review history, severity dashboards, and PDF reports
- Support tickets, with developer/admin queue access
- Source checks for common SQL injection, XSS, command execution, unsafe deserialization, YAML loading, hardcoded credentials, and untrusted file paths
- Optional OpenAI-compatible AI review, disabled by default; code is sent only when the server is configured and the user opts in for that scan
- Source files are not retained; findings store only matched line snippets and review metadata

Static rule checks are intentionally limited and are not a guarantee that code is secure. Verify results before making changes.

## Requirements

- Python 3.12+
- Node.js 20+
- PostgreSQL 14+ (or Docker Compose)

## Setup

### 1. Start PostgreSQL

From the repository root:

```powershell
Set-Location backend
Copy-Item .env.example .env
```

Set `SECRET_KEY` in `backend/.env` to a generated value. For example:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Paste the output into `SECRET_KEY`. The example placeholder is deliberately rejected by the backend.
Also generate a separate URL-safe password for `POSTGRES_PASSWORD` (for example `python -c "import secrets; print(secrets.token_urlsafe(32))"`). The Compose setup passes it to both PostgreSQL and the backend; `.dockerignore` prevents local `.env` files from entering the image. For local PostgreSQL, update `DATABASE_URL` with the corresponding username, password, and database.

With Docker installed, start the database and API from `backend`:

```powershell
docker compose up --build
```

The API is available at `http://localhost:8000`; OpenAPI docs are at `http://localhost:8000/docs`.

For a locally installed PostgreSQL instance instead:

```powershell
Set-Location backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Update `DATABASE_URL` in `backend/.env` for your local database before migrating.

### 2. Start the React frontend

In another terminal:

```powershell
Set-Location frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). Set `VITE_API_BASE_URL` in `frontend/.env` if the API is hosted elsewhere. The backend CORS allow-list is configured with `CORS_ORIGINS` in `backend/.env`.

## Roles

- **User:** create projects and reviews, see own history, export own reports, and manage own support tickets.
- **Developer:** user capabilities plus access to the support queue and ticket status updates.
- **Admin:** global dashboard, user/role administration, and support queue access.

To bootstrap an administrator, register a normal account, then run this once using a trusted database administrator:

```sql
UPDATE users SET role = 'ADMIN' WHERE email = lower('admin@example.com');
```

Roles cannot be supplied during public registration. An administrator may assign `developer` or `admin` to other accounts through the Administration screen.

## Optional AI provider

Static analysis works without an API key. To enable AI-assisted review, configure `AI_ENABLED=true`, `AI_API_KEY`, `AI_MODEL`, and (if needed) `AI_BASE_URL` in the backend environment. Keep the key only on the backend; it is never returned to the frontend. The browser presents an explicit per-review consent checkbox before source code is sent to the configured provider. Review that provider's data-retention terms before enabling this feature.

## Tests and build

```powershell
Set-Location backend
pip install -r requirements-dev.txt
py -m unittest discover -s tests
```

```powershell
Set-Location frontend
npm run build
```

## API overview

- `POST /api/v1/auth/register`, `/login`, `/refresh`, `GET /auth/me`
- `/api/v1/projects` — owner-scoped project CRUD
- `POST/GET /api/v1/analyses`, `GET /analyses/{id}`, `GET /analyses/{id}/report.pdf`
- `GET /api/v1/dashboard`
- `/api/v1/tickets` — user tickets and staff queue/status management
- `/api/v1/admin/users` — admin-only user listing and role/access updates
- `GET /api/v1/system/features` — exposes feature availability, never credentials
