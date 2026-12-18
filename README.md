# AegisReview AI

**Deterministic static security analysis for source code** — 53 rules across 22
languages, real data-flow traces, a 0–100 risk score, SARIF export and a CI
gate that can block a merge. Four role-based dashboards (Admin, User,
Developer, Support) wrap the engine in a production-style security operations
console.

- **Live app:** https://aegisreview-ai.vercel.app
- **Landing page:** https://aegisreview-ai.vercel.app/ · **Dashboard:** `/app`
- **License:** MIT · **Version:** 2.0.0

Same input always produces the same report. No LLM is required for scanning —
the deterministic engine runs offline, which is what makes it safe to wire into
a pipeline. AI review is an *optional*, consent-based extra that reports `503`
honestly when no provider key is configured.

---

## Documentation

All documentation lives in [`docs/`](docs/) and describes only what exists in
this repository:

| Document | Contents |
|---|---|
| [01 — Architecture](docs/01-architecture.md) | Frontend/backend structure, request flow, project layout |
| [02 — Technology stack](docs/02-tech-stack.md) | Languages, frameworks, libraries |
| [03 — Database](docs/03-database.md) | Supabase/PostgreSQL setup, tables, relationships, migrations |
| [04 — Authentication & roles](docs/04-auth-and-roles.md) | Login flow, JWT, RBAC layers, the four roles, URL guard |
| [05 — API reference](docs/05-api-reference.md) | Every endpoint with methods and permissions |
| [06 — Scanning engine](docs/06-scanning-engine.md) | How a scan works: rules, traces, scoring, AI review, reports |
| [07 — Deployment](docs/07-deployment.md) | Vercel, Supabase, environment variables, backend hosting |
| [08 — Development guide](docs/08-development-guide.md) | Install, run, test, migrate |

Project reports from earlier phases:
[FINAL_REPORT.md](docs/FINAL_REPORT.md) ·
[REQUIREMENTS_AUDIT.md](docs/REQUIREMENTS_AUDIT.md)

---

## The four dashboards

Every signed-in user sees only the workspace their role is granted. The
sidebar, home route and pages are computed from the role, and the server
enforces the same rules on every API call — guessing a URL or calling an API
directly with the wrong role returns `403`.

| Role | Home route | Workspace |
|---|---|---|
| **Admin** | `/app/admin` | Platform overview, users & roles, projects (incl. assignment), reports, activity, tickets, rule catalog |
| **User** | `/app/overview` | Upload projects, start scans, findings, scan history, reports, tickets |
| **Developer** | `/app/developer` | Assigned projects, findings on those projects, remediation guidance, triage |
| **Support** | `/app/support` | Ticket queue, conversations with users/developers, status updates, notifications |

---

## Quick start

```bash
git clone https://github.com/Eagle-AS0/aegisreview-ai
cd aegisreview-ai
pip install -r requirements.txt
python run.py            # landing page at http://localhost:8000/ · app at /app
```

Sign in with the seeded demo account — `demo@aegis.dev` / `aegis-demo-2024`
(admin). Local development uses a zero-config SQLite file (`aegis.db`); set
`DATABASE_URL` to a PostgreSQL URL to use Postgres instead.

## Testing

```bash
python -m pytest            # 186 backend/API tests
BASE_URL=http://127.0.0.1:8000 python deploy/e2e.py   # 65 end-to-end checks (uploads, ZIP scan,
                                                       # reports, tickets, RBAC, assignment)
```

Browser-level role tests (Playwright) verify each dashboard, the sidebar per
role, and that cross-role URLs redirect to the role's own home.

## Stack in one line

Python 3.11+ · FastAPI · SQLAlchemy 2 · Pydantic 2 · JWT (python-jose) ·
bcrypt · PostgreSQL (Supabase) or SQLite · vanilla-JS single-page frontend with
a custom CSS design system · deployed as one serverless function on Vercel.

See [docs/02-tech-stack.md](docs/02-tech-stack.md) for the full list and
[docs/07-deployment.md](docs/07-deployment.md) for how the production app is
hosted.
