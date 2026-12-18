# 02 — Technology stack

Everything the project actually uses. No other frameworks or services are
involved.

## Languages

| Language | Where |
|---|---|
| **Python 3.11+** | Backend, scanning engine, tests |
| **JavaScript (ES2022, browser modules)** | Frontend SPA, landing page |
| **HTML5 / CSS3** | Templates, custom design system (no CSS framework) |
| **SQL** | Schema is defined in SQLAlchemy; migrations run on boot |

The scanning engine *supports* 22 analysis target languages (Python, JS/TS,
Java, Go, PHP, Ruby, C#, C/C++, Rust, Kotlin, Swift, SQL, shell, YAML/Terraform,
Dockerfile, …) — see `GET /api/languages`.

## Backend frameworks and libraries

From `requirements.txt` (versions pinned):

| Package | Purpose |
|---|---|
| `fastapi==0.168.1` | HTTP API framework, routing, dependency injection |
| `starlette==1.10.0` | ASGI toolkit underneath FastAPI |
| `uvicorn[standard]==0.34.0` | ASGI server (local development) |
| `sqlalchemy==2.0.36` | ORM: models, queries, migrations support |
| `pydantic[email]==2.10.4` | Request/response validation, email types |
| `pydantic-settings==2.7.0` | Environment-driven configuration |
| `python-jose[cryptography]==3.5.0` | JWT access/refresh token signing |
| `bcrypt==4.2.1` | Password hashing |
| `python-multipart==0.0.34` | Multipart form parsing (file uploads) |
| `psycopg2-binary==2.9.10` | PostgreSQL driver (production) |
| `dulwich==1.2.22` | Pure-Python git clone (repository scans; used as fallback when no `git` binary exists, e.g. serverless) |

Dev-only (`requirements-dev.txt`, `tests/`): `pytest`, `httpx` (API test
client), Playwright (browser role tests).

## Frontend

- **No framework** — vanilla JavaScript ES modules (`app.js`, `api.js`,
  `ui.js`, `landing.js`).
- **No build step** — files are served as-is; the Vercel build only copies
  them to `public/`.
- **Custom design system** — `tokens.css` defines color/type/spacing/motion
  tokens (Inter + JetBrains Mono, graphite surfaces, one teal accent,
  severity colors reserved for severity); `app.css` builds components on top.
- **Charts** — hand-rolled DOM/CSS bars and an SVG score ring (no chart
  library).

## Database

- **Production:** PostgreSQL hosted on **Supabase** (eu-west-1), connected
  through the `POSTGRES_URL` environment variable (Vercel integration —
  see [07 — Deployment](07-deployment.md)).
- **Local development:** SQLite file `aegis.db` by default (zero config).
- **Access:** SQLAlchemy 2.0 ORM; driver `psycopg2` (Postgres) or built-in
  `sqlite3`.

## AI (optional)

`aegis/ai.py` calls any **OpenAI-compatible** chat endpoint
(`AI_BASE_URL`, default `https://api.openai.com/v1`). Disabled by default —
without `AI_ENABLED=true` **and** `AI_API_KEY`, `POST /api/scans/{id}/ai-review`
answers `503` with a clear message and never fabricates results. Scan data is
sent only when the user ticks the consent checkbox.

## Tooling

| Tool | Purpose |
|---|---|
| `pytest` | 186 backend/API tests |
| `deploy/e2e.py` | 65 end-to-end HTTP checks against any base URL |
| Playwright | Browser role-dashboard tests (20 checks) |
| `Makefile` | Common shortcuts (`make test`, …) |
| `Dockerfile` + `docker-compose.yml` | Containerized local run (optional) |
