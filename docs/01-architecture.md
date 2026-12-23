# 01 — Architecture

AegisReview is a **monolithic web application**: one Python backend that serves
a JSON API *and* a single-page frontend, backed by one database. There are no
microservices and no separate frontend build.

```
Browser
  │
  ├──  GET /            → landing page (static HTML)
  ├──  GET /app         → SPA shell (static HTML + app.js)
  ├──  GET /static/*    → CSS / JS assets
  └──  /api/*           → FastAPI JSON API
        │
        ▼
  FastAPI app (aegis/api/app.py)
    ├── auth layer        JWT verification, role resolution
    ├── route handlers    validation via Pydantic schemas
    ├── scanning engine   aegis/engine/ (pure Python, no network)
    ├── AI module         aegis/ai.py (optional, consent-gated)
    └── persistence       SQLAlchemy 2 → PostgreSQL (prod) / SQLite (dev)
```

## Backend

| Piece | File | Responsibility |
|---|---|---|
| ASGI app | `aegis/api/app.py` | All 51 routes, RBAC dependencies, bootstrap/seed |
| Schemas | `aegis/api/schemas.py` | Pydantic request/response models |
| ORM models | `aegis/db.py` | 12 tables, enums, schema migration on boot |
| Settings | `aegis/config.py` | pydantic-settings, env resolution, DB URL fallback |
| Security | `aegis/security.py` | Password hashing, JWT create/decode, dependencies |
| Engine | `aegis/engine/*` | Rules, analyzer, scoring, exporters, CI policy |
| AI | `aegis/ai.py` | Optional OpenAI-compatible review (503 when unset) |
| Repo fetch | `aegis/repofetch.py` | Git clone via `dulwich` or `git` binary |

The backend is stateless (JWT sessions), so it scales horizontally; the only
shared state is the database.

## Frontend

No framework and no bundler — plain ES modules loaded by the browser:

| File | Role |
|---|---|
| `static/landing.html` + `js/landing.js` + `css/landing.css` | Marketing page |
| `static/index.html` + `js/app.js` | The SPA: auth, routing, all dashboards |
| `js/api.js` | `AegisAPI` — every backend call in one place |
| `js/ui.js` | DOM helpers (modals, toasts, score chips, icons) |
| `css/tokens.css` | Design tokens: colors, type, spacing, motion |
| `css/app.css` | App component styles |

**Routing** is history-based (`pushState`): URLs look like `/app/admin`,
`/app/developer`, `/app/scan/<id>`. On every navigation the client:

1. Reads the path → maps it to a page id (`routeFromLocation`).
2. Checks the page against the signed-in role (`allowedViews`) — a cross-role
   URL is redirected to that role's home page.
3. Renders the page and rebuilds the sidebar for the role (`buildRail`).

The server does not render pages; it only serves the shell and enforces API
permissions. A malicious user who forges a URL still cannot read data — every
`/api/*` call re-checks the role server-side.

## Request flow (example: start a scan)

1. `POST /api/scans/upload` with a ZIP + JWT bearer token.
2. Auth dependency verifies the token and loads the user (role from DB).
3. Upload is size-checked (`MAX_UPLOAD_MB`), extracted to a temp dir.
4. `engine.scan_path()` runs the deterministic rules → `Scan` + `Finding` rows.
5. Response: score, verdict, per-severity counts, finding list.
6. The SPA renders it and offers report generation
   (`POST /api/scans/{id}/reports`) in HTML / Markdown / JSON / SARIF.

## Project structure

```
aegisreview-ai/
├── run.py                  # dev entrypoint (uvicorn on :8000)
├── api/index.py            # Vercel serverless entrypoint (imports `app`)
├── vercel.json             # Vercel build + function config
├── requirements.txt        # runtime dependencies
├── aegis/
│   ├── api/                #   FastAPI app + schemas
│   ├── engine/             #   deterministic scanning engine
│   ├── db.py              #   SQLAlchemy models + migrations
│   ├── config.py          #   settings
│   ├── security.py        #   JWT / passwords
│   ├── ai.py              #   optional AI review
│   ├── repofetch.py       #   git clone helper
│   └── static/            #   frontend (HTML/CSS/JS)
├── tests/                  # pytest suite (186 tests)
├── deploy/e2e.py           # end-to-end checks (65)
├── docs/                   # this documentation
└── samples/                # sample vulnerable apps for demos
```
