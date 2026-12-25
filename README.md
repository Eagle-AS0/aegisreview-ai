# AegisReview AI

**Deterministic static security analysis for source code** — 53 rules across 22
languages, real data-flow traces, a 0–100 risk score, HTML/Markdown/JSON/
SARIF/PDF export and a CI gate that can block a merge. Four role-based dashboards (Admin, User,
Developer, Support) wrap the engine in a production-style security operations
console.

- **Live app:** https://aegisreview-ai.vercel.app
- **Landing page:** https://aegisreview-ai.vercel.app/ · **Dashboard:** `/app`
- **License:** MIT · **Version:** 2.6.0

Same input always produces the same report. No LLM is required for scanning —
the deterministic engine runs offline, which is what makes it safe to wire into
a pipeline. AI review is an *optional*, consent-based extra that reports `503`
honestly when no provider key is configured.

Every finding is labelled with where it came from — **Static scanner** or
**Dependency analysis** — AI suggestions always render as
**“AI suggestion · unverified”** until a real Developer verifies them, and the
fix-verification loop (Fix Suggested → Fix Submitted → Verification in
Progress → Resolved/Reopened) is enforced server-side. Project-scoped chat
connects a project owner with their assigned Developer; ticket creators can
reply to and close their own tickets.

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
| [09 — Troubleshooting](docs/09-troubleshooting.md) | Login, scan, report, database and deployment problems — with real fixes |
| [10 — Dashboards guide](docs/10-dashboards-guide.md) | How to use each of the four role workspaces |
| [11 — Authentication setup](docs/11-auth-setup.md) | Password, Google/GitHub/Microsoft/Apple sign-in, e-mail reset & verification, env vars, redirect URIs, test results |
| [12 — Redesign, auth flow & operations](docs/12-redesign-auth-and-operations.md) | Audit findings, clean login/signup design, remember-me storage, PDF reports, deployment & remaining configuration |
| [COMPLETE_APPLICATION_AUDIT](docs/COMPLETE_APPLICATION_AUDIT.md) | Full functional audit: 118-check API probe, defects found & fixed, by-design behaviours |
| [INTERNAL_SERVER_ERROR_FIXES](docs/INTERNAL_SERVER_ERROR_FIXES.md) | Every error-path fix with root cause and the observed before/after responses |
| [AI_PROVIDER_AND_MODEL_WORKFLOW](docs/AI_PROVIDER_AND_MODEL_WORKFLOW.md) | BYOK configuration, connection test, fail-closed AI review, transparency fields |
| [USER_WORKFLOW](docs/USER_WORKFLOW.md) | End-to-end user journey: scans, findings, review loop, chat, tickets |
| [DEVELOPER_WORKFLOW](docs/DEVELOPER_WORKFLOW.md) | Assignment gate, review queue, fix-verification status loop, verdicts |
| [ROLE_PERMISSION_MATRIX](docs/ROLE_PERMISSION_MATRIX.md) | Capability × role matrix, server-side enforcement, flagged ambiguities |
| [CHAT_SYSTEM](docs/CHAT_SYSTEM.md) | Project chat design: participants, unread mechanics, persistence, guarantees |
| [QA_TEST_REPORT](docs/QA_TEST_REPORT.md) | Executed test matrix (A–E levels, security) with statuses and evidence |
| [KNOWN_ISSUES](docs/KNOWN_ISSUES.md) | Open items, deployment-side configuration, flagged clarifications |
| [INFRASTRUCTURE](docs/INFRASTRUCTURE.md) | Docker/Redis/Terraform/K8s/CI status with honest verification classification |
| [DOCKER](docs/DOCKER.md) · [REDIS_ARCHITECTURE](docs/REDIS_ARCHITECTURE.md) | container setup · background-job design & guarantees |
| [OAUTH_CONFIGURATION](docs/OAUTH_CONFIGURATION.md) · [ENVIRONMENT_VARIABLES](docs/ENVIRONMENT_VARIABLES.md) | provider runbook · full env reference |
| [CICD](docs/CICD.md) · [KUBERNETES](docs/KUBERNETES.md) · [TERRAFORM](docs/TERRAFORM.md) | pipeline stages & rollback · self-hosting path · IaC |
| [system-design/](docs/system-design/) | 8 architecture documents with 10 Mermaid diagrams matching the implementation |
| [AUTHENTICATION_AND_ONBOARDING_TESTS](docs/AUTHENTICATION_AND_ONBOARDING_TESTS.md) | §17 test record — signup, developer approval, password recovery, onboarding (20 scenarios) |
| [database/](docs/database/) | §18 database work: [AUDIT](docs/database/DATABASE_AUDIT.md) (why prod ≠ Supabase, F1–F9 evidence) · [DESIGN](docs/database/DATABASE_DESIGN.md) (28 tables, module decisions) · [ER_DIAGRAM](docs/database/ER_DIAGRAM.md) · [RLS_SECURITY](docs/database/RLS_SECURITY.md) · [STORAGE_ARCHITECTURE](docs/database/STORAGE_ARCHITECTURE.md) · [MIGRATIONS](docs/database/DATABASE_MIGRATIONS.md) (10 applied + cutover runbook) · [TEST_REPORT](docs/database/DATABASE_TEST_REPORT.md) (13 live probes + 451 pytest) |

Project reports from earlier phases:
[FINAL_REPORT.md](docs/FINAL_REPORT.md) ·
[REQUIREMENTS_AUDIT.md](docs/REQUIREMENTS_AUDIT.md)

---

## Sign-in options

* **Email + password** for all four roles (registration offers User,
  Developer, Support — Admin is granted only by an existing admin).
* **Social login:** Google, GitHub, Microsoft, Apple — real OAuth
  authorization-code flow, secrets server-side only. Buttons appear honestly
  disabled until the provider credentials are configured
  (see [docs/11 — Authentication setup](docs/11-auth-setup.md) for env vars
  and redirect URIs).
* **E-mail flows:** forgot/reset password and e-mail verification activate
  when SMTP is configured; otherwise the UI says so plainly instead of
  pretending an email was sent.

New social accounts always start with the **user** role; sessions, RBAC, and
the dashboards behave exactly as before.

---

## The four dashboards

Every signed-in user sees only the workspace their role is granted. The
sidebar, home route and pages are computed from the role, and the server
enforces the same rules on every API call — guessing a URL or calling an API
directly with the wrong role returns `403`.

| Role | Home route | Workspace |
|---|---|---|
| **Admin** | `/app/admin` | Platform overview, users & roles, projects (incl. assignment), reports, activity, tickets, rule catalog |
| **User** | `/app/overview` | Upload projects, start scans, findings, scan history, reports, tickets, project chat, review loop |
| **Developer** | `/app/developer` | Assigned projects, review queue with fix-verification loop, findings on those projects, remediation guidance, triage, project chat |
| **Support** | `/app/support` | Ticket queue, conversations with users/developers, status updates, notifications |

---

## Quick start

```bash
git clone https://github.com/Eagle-AS0/aegisreview-ai
cd aegisreview-ai
pip install -r requirements.txt
python run.py            # landing page at http://localhost:8000/ · app at /app
```

Create the first account at `/app` (**Create one**, or `/app?mode=register`):
on an empty database the first registered user automatically becomes the
**administrator**. There are no demo accounts or shared passwords in the
product — for local evaluation only you may set `SEED_DEMO=true`, which
seeds demo users on first boot (never enable it in production).

The sign-in screen is deliberately minimal — logo, email, password,
remember-me and forgot-password — and first sign-in shows a short welcome;
**Help & guide** in the sidebar documents scans, severity levels, reports
and support. Local development uses a zero-config SQLite file (`aegis.db`); set
`DATABASE_URL` to a PostgreSQL URL to use Postgres instead.

## Testing

```bash
python -m pytest            # 451 backend/API tests (engine, auth, RBAC, reports incl. PDF,
                            # database schema/cascades/RLS semantics)
SEED_DEMO=true BASE_URL=http://127.0.0.1:8000 python deploy/e2e.py   # end-to-end checks against a
                                                       # seeded local instance (uploads, ZIP scan,
                                                       # reports, tickets, RBAC, password reset)
```

Browser-level role tests (Playwright) verify each dashboard, the sidebar per
role, and that cross-role URLs redirect to the role's own home.

## Data & security architecture (verified 2026-12-25)

The app's persistence layer is a **28-table PostgreSQL schema** (SQLAlchemy 2
models in `aegis/db.py` ⇄ 10 versioned migrations in `supabase/migrations/`),
verified to **zero drift** against the live Supabase database — 47 foreign
keys with explicit `ON DELETE` actions (ownership cascades, attribution
`SET NULL`), 10 unique constraints, 8 CHECK domains, 2 native enums and 66
indexes. Highlights:

* **Owns nothing it doesn't model, models nothing it doesn't own** — uploads
  are analysed transiently and discarded (metadata-only `project_files`); AI
  keys are stored **Fernet-encrypted, never plaintext**; API keys, reset
  tokens and OAuth codes are stored as **SHA-256 hashes**.
* **Security in depth** — every table has RLS enabled with a deny-by-default
  wall for the REST roles (authorization happens server-side from
  `users.role`; the browser never holds any DB or service key), and the four
  storage buckets are **private** with owner-scoped policies.
* **RBAC** — 24 permissions × 5 roles (`super_admin`/`admin`/`developer`/
  `support`/`user`) seeded as 66 canonical `role_permissions` rows; developer
  access to other users' data exists **only** via the three admin-granted
  assignment links.
* **Verified, not claimed** — 13 live SQL probes (FK/CHECK/UNIQUE/enum/NOT
  NULL violations, cascade + SET NULL deletes, RLS denials) and 451 pytest
  tests, all recorded in [docs/database/DATABASE_TEST_REPORT.md](docs/database/DATABASE_TEST_REPORT.md).
* **Honest production note** — the deployed app reports
  `database_engine: postgresql`, but which PostgreSQL instance actually backs
  production is not verifiable from the repo; the parity-complete Supabase
  project is the cutover target and the operator runbook is
  [docs/database/DATABASE_MIGRATIONS.md §4](docs/database/DATABASE_MIGRATIONS.md).

## Infrastructure

The product stays **100% web-based**: users never install anything. Deployment
runs on Vercel (SPA + serverless API); the parity-verified Supabase Postgres
project is the production database target (see the note above). Optional managed
infrastructure upgrades the platform without changing that:

* **Background scan jobs** — set `REDIS_URL` and run `python -m aegis.worker`
  (Docker Compose or Kubernetes). Uploads become queued jobs with retries,
  duplicate prevention, crash recovery and dead-lettering; the database is
  always the source of truth. Without Redis everything scans inline, exactly
  as before.
* **Docker** — production-grade multi-stage, non-root, healthchecked image
  (`Dockerfile` + `docker-compose.yml` for local/integration).
* **Terraform** — reusable modules (Upstash Redis, Vercel project) with
  dev/staging/production roots; validated in CI.
* **Kubernetes** — complete manifests (probes, HPA, network policies, rolling
  updates) validated in CI; deployed only when a cluster is actually chosen.
* **Observability** — request IDs on every response, structured JSON logs,
  Prometheus metrics at `/api/metrics`, DB/Redis/job health in `/api/health`.

Every feature's verification status: [docs/INFRASTRUCTURE.md](docs/INFRASTRUCTURE.md).

## Stack in one line

Python 3.11+ · FastAPI · SQLAlchemy 2 · Pydantic 2 · JWT (python-jose) ·
bcrypt · PostgreSQL (Supabase) or SQLite · vanilla-JS single-page frontend with
a custom CSS design system · deployed as one serverless function on Vercel.

See [docs/02-tech-stack.md](docs/02-tech-stack.md) for the full list and
[docs/07-deployment.md](docs/07-deployment.md) for how the production app is
hosted.
