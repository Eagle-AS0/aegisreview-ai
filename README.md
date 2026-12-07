# AegisReview AI

A project security review platform with a React frontend, FastAPI API, PostgreSQL persistence, role-based access, and evidence-backed static checks for complete ZIP archives.

## Features

- Secure registration/login with bcrypt and short-lived JWT access tokens
- Admin, developer, and user roles; new registrations are always users
- Bounded ZIP uploads that inspect supported files and folders without extracting to disk or executing archive contents
- Project structure and technology inventory, file-aware findings, a disclosed heuristic health score, persisted review history, and PDF reports
- User, developer, and admin dashboards; admin project, review, account, and activity views
- Support tickets with admin assignment, role-scoped conversations, notifications, and status tracking
- Source checks for common SQL injection, XSS, command execution, unsafe deserialization, YAML loading, hardcoded credentials, and untrusted file paths
- Optional OpenAI-compatible AI review, disabled by default; code is sent only when the server is configured and the user opts in for that scan
- Source archives are not retained; findings store only matched line snippets and review metadata
- Dependency checks cover manifest pinning and lockfile presence only; they do not query CVE databases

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

## Roles and first administrator

- **User:** create projects, upload ZIPs for review, view own findings/history and PDF reports, and communicate through support tickets.
- **Developer:** use the review workspace, view assigned and self-created tickets, reply to users, update ticket status, and view personal work history.
- **Admin:** view platform-wide users, projects, reviews, and activity; manage roles and accounts; assign support tickets to active developers.

Public registration creates user accounts only. Start the database and apply migrations (`alembic upgrade head` for a local PostgreSQL setup; Docker Compose applies them at API startup), then run the following command from `backend`. It securely prompts for the account details and password (the password is not echoed or passed as a command-line argument):

```powershell
py -m app.cli create-admin
```

The command refuses to create another administrator once one exists. If the intended administrator already registered, enter that account's email to promote it and set its password to the prompted value. An administrator can then assign `developer` or `admin` roles through the Administration screen.

## Project archive review

Create a project, then upload a ZIP from its project card. Uploads are limited to 25 MB, 2,000 entries, 50 MB of uncompressed data, and bounded per-file sizes and compression ratios. Path traversal, absolute paths, symlinks, encrypted members, and unsupported/empty archives are rejected. Common generated and dependency directories are excluded. Supported text files are inspected in memory and never executed or retained. The report lists the inspected file count, detected technologies and structure, finding evidence and paths, and an explainable heuristic health score (100 minus 25/15/8/3 per critical/high/medium/low finding, floored at 0). These rule-based checks are not a complete security audit.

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
- `/api/v1/tickets` — role-scoped ticket creation, assignment, messages, and status management
- `/api/v1/notifications` — account-scoped notifications
- `/api/v1/admin/projects`, `/admin/analyses`, `/admin/activity` — admin-only platform review and activity views
- `/api/v1/admin/users` — admin-only user listing and role/access updates
- `GET /api/v1/system/features` — exposes feature availability, never credentials
