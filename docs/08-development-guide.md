# 08 — Development guide

## Requirements

- Python **3.11+**
- `pip` (and optionally Docker for container runs)
- No Node.js toolchain is needed — the frontend is plain browser JS.

## Install & run

```bash
git clone https://github.com/Eagle-AS0/aegisreview-ai
cd aegisreview-ai
python -m venv .venv && source .venv/bin/activate     # optional but recommended
pip install -r requirements.txt
cp .env.example .env                                  # optional; defaults work for local dev
python run.py                                         # http://localhost:8000
```

- Landing page: `/` · Dashboard: `/app`
- Demo login (seeded on first boot, `SEED_DEMO=true`):
  `demo@aegis.dev` / `aegis-demo-2024`
- Local data goes to the SQLite file `aegis.db` (delete it to reset).

### Configuration

All settings are environment variables read by `aegis/config.py`
(pydantic-settings; a local `.env` file works). The important ones are listed
in [07 — Deployment](07-deployment.md#environment-variables) and
`.env.example`.

## Tests

```bash
# Backend / API suite (188 tests)
python -m pytest

# End-to-end checks against a running server (72 checks:
# auth, scans, ZIP upload, reports, tickets, RBAC, assignment, admin)
python run.py &                                        # or any base URL
BASE_URL=http://127.0.0.1:8000 python deploy/e2e.py
BASE_URL=https://aegisreview-ai.vercel.app python deploy/e2e.py   # production
```

Browser role tests (Playwright, used during the dashboard work) log in as each
role and assert: correct home route, correct sidebar, cross-role URL
redirects, zero console errors.

## Database migrations

There are no manual migration files. On startup the app ensures the schema
matches the models (`_ensure_schema` in `aegis/db.py`):

- creates missing tables,
- adds missing columns (`ALTER TABLE … ADD COLUMN`) — works on SQLite and
  PostgreSQL,
- seeds demo data when `SEED_DEMO=true`.

To inspect the local schema: `sqlite3 aegis.db .schema`.
When you change a model, add the matching column handling to
`_ensure_schema` so existing databases upgrade in place.

## Code map (where to change what)

| I want to… | Look at |
|---|---|
| Add an API endpoint | `aegis/api/app.py` (routes) + `aegis/api/schemas.py` (validation) |
| Enforce/extend permissions | `aegis/security.py` + route dependencies in `app.py` |
| Add/modify a scan rule | `aegis/engine/rules.py` (+ tests in `tests/`) |
| Change scoring/verdict | `aegis/engine/models.py` (`score`, `grade`, `verdict`) |
| Change exports | `aegis/engine/exporters.py` |
| Add a DB field | `aegis/db.py` model **and** `_ensure_schema` |
| Add a dashboard page | `static/js/app.js` (`PAGES`, `ROLE_NAV`, render function) |
| Change API calls from the UI | `static/js/api.js` |
| Restyle the app | `static/css/tokens.css` (tokens) → `static/css/app.css` (components) |

## Code style & checks

- Python: standard library style, type hints on public functions; run
  `python -m pytest` before pushing.
- JavaScript: ES modules, no transpile; sanity-check syntax with
  `node --check static/js/app.js`.
- Never commit secrets — `.env`, `.aegis_secret` and key files are
  git-ignored.

## Git workflow

- Work on `pdf-requirements-implementation`; **do not push `main`**.
- Push via the repository remote (SSH deploy key is configured for this
  project).
- After pushing a deployable change, run the E2E suite against production
  (command above) before opening/merging the PR.
