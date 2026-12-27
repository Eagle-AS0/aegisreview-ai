<div align="center">

<img src="aegis/static/img/logo-full.png" alt="AegisReview AI" width="340">

**AI-Assisted Application Security Review Platform**

Deterministic SAST for source-code projects — with structured findings,
remediation guidance, a human developer-verification loop and optional
AI-assisted explanations on the user's own provider key.

[Live app](https://aegisreview-ai.vercel.app/) ·
[Documentation](docs/01-architecture.md) ·
[API reference](docs/05-api-reference.md) ·
[Report an issue](https://github.com/Eagle-AS0/aegisreview-ai/issues)

![CI](https://github.com/Eagle-AS0/aegisreview-ai/actions/workflows/ci.yml/badge.svg)
![License](https://img.shields.io/badge/license-MIT-blue.svg)
![Python](https://img.shields.io/badge/python-3.11%2B-informational.svg)
![FastAPI](https://img.shields.io/badge/backend-FastAPI-informational.svg)
![SQLAlchemy](https://img.shields.io/badge/ORM-SQLAlchemy%202-informational.svg)

</div>

---

## Table of contents

1. [What it does](#1-what-it-does)
2. [Product tour](#2-product-tour)
3. [Feature map](#3-feature-map)
4. [System architecture](#4-system-architecture)
5. [User workflows](#5-user-workflows)
6. [Engineering decisions](#6-engineering-decisions--system-design-considerations)
7. [Database design](#7-database-design-and-data-flow)
8. [API architecture](#8-api-architecture)
9. [Security engineering](#9-security-engineering)
10. [Technology stack (verified)](#10-technology-stack--verified-only)
11. [Deployment & infrastructure](#11-deployment--infrastructure)
12. [Installation & local development](#12-installation--local-development)
13. [Testing & quality assurance](#13-testing--quality-assurance)
14. [Project structure](#14-project-structure)
15. [Limitations & roadmap](#15-limitations--roadmap)
16. [Contributing](#16-contributing)
17. [Engineering case study](#17-engineering-case-study-how-the-system-was-built)

---

## 1. What it does

AegisReview AI helps developers and project owners understand security
weaknesses in their source code. Paste a snippet, upload a ZIP, or point at a
public repository; a deterministic engine returns findings with real data-flow
evidence, a 0–100 risk score, release verdicts and exportable reports. Where a
raw scanner's output overwhelms beginners, AegisReview adds layered
explanations — technical detail, a beginner-friendly "why this matters", and
concrete fixes — plus an optional AI second opinion and a human developer
verification loop for teams.

**The problems it addresses**

| Problem | How AegisReview responds |
|---|---|
| Developers don't understand the vulnerabilities scanners report | Every finding carries CWE mapping, a data-flow trace (source → sink), a plain-language "why", and a copy-paste fix |
| Manual security reviews are slow | 53 deterministic rules across 22 languages produce the same verdict in seconds, zero LLM cost or variance |
| Beginner-unfriendly scanner output | Severity × confidence scoring, per-finding triage (fixed / ignored / false-positive), and beginner vs technical explanation modes |
| Findings need tracking to closure | Scan history, per-project health scores, triage fingerprints that survive rescans, and an 11-state developer review loop |
| Users and developers need structured communication | Project-scoped chat, review threads with staff-only notes, and a fix-verification status machine |

- **Live application:** <https://aegisreview-ai.vercel.app/>
- **Interactive demo (no account):** <https://aegisreview-ai.vercel.app/demo>
- **Repository:** <https://github.com/Eagle-AS0/aegisreview-ai>

> **Honest boundary:** deterministic scanner results and AI output are kept
> strictly separate. AI suggestions always render as *"AI suggestion ·
> unverified"* until a human developer verifies them; the scanner never calls
> an LLM.

---

## 2. Product tour

Real screenshots of the running application, captured in CI (Playwright
driving Chrome against a seeded instance — never mocked-up images).

| | |
|---|---|
| ![Login](screenshots/01-login.png) | ![Onboarding](screenshots/02-onboarding.png) |
| **Sign in** — minimal email/password gate; "Continue with Google" appears once `GOOGLE_CLIENT_ID` is configured; "Forgot password?" opens the reset flow | **First-time onboarding** — role choice and guided setup, skippable step by step |
| ![User dashboard](screenshots/03-user-dashboard.png) | ![New scan](screenshots/05-new-scan.png) |
| **User dashboard** — live scan results, score trend, remediation progress | **New scan** — snippet / file / ZIP / repository |
| ![Projects](screenshots/04-projects.png) | ![Findings](screenshots/06-findings.png) |
| **Projects** — group scans by application | **Findings** — every issue across scans, with filters |
| ![Scan result](screenshots/10-finding-detail.png) | ![Taint trace](screenshots/taint-trace.png) |
| **Scan result** — score, severity bands, rule breakdown, export buttons | **Finding detail** — real taint trace from source to sink |
| ![Project chat](screenshots/08-project-chat.png) | ![Developer workspace](screenshots/13-developer-dashboard.png) |
| **Project chat** — message the assigned developer, unread indicators | **Developer workspace** — assigned projects and findings awaiting verification |
| ![Admin console](screenshots/14-admin-console.png) | ![AI provider config](screenshots/11-ai-config.png) |
| **Admin console** — users, roles, projects, activity, platform statistics | **AI provider configuration** — BYOK, keys encrypted at rest |

More surfaces, same application:

| | |
|---|---|
| ![Reports](screenshots/07-reports.png) | ![Tickets](screenshots/09-tickets.png) |
| **Reports** — generated report history and downloads | **Support tickets** — raise and track requests |
| ![Repository scan form](screenshots/repo-form.png) | ![Repository scan result](screenshots/repo-result.png) |
| **Repository scan** — GitHub/GitLab/Bitbucket/Codeberg URL | **Dogfood** — this repository scanned by its own engine (109 files, score 63/100 — it honestly flags the CI capture password) |
| ![Profile](screenshots/12-profile.png) | ![Light theme](screenshots/light-theme.png) |
| **Profile** — name, phone, bio | **Light theme** — the full UI has a light mode |

**Still pending (honest placeholders, not fabricated):**

| Item | Status |
|---|---|
| Login screen with the Google Identity Services button rendered | ☐ awaits owner-side `GOOGLE_CLIENT_ID` (see [docs/GOOGLE_AUTH_SETUP.md](docs/GOOGLE_AUTH_SETUP.md)) — the button is feature-flagged on that setting and CI captures without it |

---

## 3. Feature map

Everything below exists in the code and is exercised by tests; see the linked
test files in [§13](#13-testing--quality-assurance).

### Security analysis

- Project creation with per-owner slug uniqueness; ZIP / single-file / snippet
  / public-repository inputs (zip-slip, traversal, size and binary guards
  before a byte is read)
- 53 deterministic rules across 22 languages mapped to 43 CWE classes;
  taint tracing separates *confirmed* flows from *potential* ones
- Severity classification (critical / high / medium / low / info) with
  confidence; comments and strings masked before matching
- Finding triage with stable fingerprints that survive rescans; scan history
  and per-project health scores
- Report export: HTML, Markdown, JSON, SARIF 2.1.0 (GitHub code-scanning
  compatible) and PDF
- CI gate policy (`max-critical 0`, `min-score 80`) via a ready-made GitHub
  Actions workflow and `POST /api/ci/gate`

### AI-assisted review (BYOK — bring your own key)

- Per-user provider configuration (OpenAI-compatible endpoints; provider
  catalog and model selection)
- **API keys are encrypted at rest** (Fernet, `cryptography`); plaintext keys
  are never written — key storage is refused outright if no encryption key
  can be derived
- Connectivity test with sanitized error categories (`error_category`, never
  raw provider errors); per-user hourly rate limits
- AI suggestions are stored separately (`source = ai | rule`), rendered as
  unverified until a human developer verifies them, and never merged into
  deterministic verdicts

### User experience

User dashboard, project management, finding triage, reports, developer
assistance requests, project-scoped chat with unread tracking, notifications
feed, profile & account settings (§17 profile fields, avatar with
size-capped validation), password change, logout-everywhere (`session_epoch`).

### Developer experience

Developer application → Super-Admin approval gate (pending applicants never
see developer surfaces), assigned-projects workspace, review queue with an
11-state server-enforced lifecycle, per-finding verdicts, remediation
recommendations, review threads with staff-only internal notes, fix-
verification workflow (Fix Suggested → Fix Submitted → Verification in
Progress → Resolved/Reopened).

### Administration (Super Admin)

User management (create/edit/suspend/delete with manual-cascade safeguards:
never self-delete, never the last admin), role management (only Super Admin
grants roles; role changes are audit-logged), developer application
approve/reject/info-required, platform settings, supported-languages registry,
API-product administration (customers, keys, usage), system activity feed
(`system_logs`: actor, action, IP), health overview (`/api/admin/health`).

### Support

Authorized support workspace only: ticket queue and replies on tickets routed
to support, sanitized AI-error diagnostics (`error_category`) — support never
sees user source code, AI keys, or password material. Cross-role access is
denied server-side and covered by the RBAC test matrix.

### Authentication

Email + password (bcrypt), Google Identity Services sign-in (FedCM, official
Google button, server-side RS256/JWKS ID-token validation), GitHub /
Microsoft / Apple OAuth authorization-code flows with PKCE, email
verification & password recovery via SMTP (honest "not configured" answers
instead of fake emails), single-use exchange codes, refresh tokens with
session epochs. New social accounts always start as `user`; Google profile
data never grants roles.

**Google Sign-In (status 2026-12-27):** implemented and covered by a 37-test
OAuth suite (CSRF/state, linking, role safety, session persistence, the full
onboarding → developer-request → pending chain). To activate in production:
create a Google Cloud **Web** OAuth client with JavaScript origin
`https://aegisreview-ai.vercel.app`, set `GOOGLE_CLIENT_ID` on Vercel, and
redeploy — the button appears on the login and signup screens
(`GOOGLE_CLIENT_SECRET` is optional and only enables the PKCE redirect
fallback; the GIS flow needs no secret). Checklist:
`docs/GOOGLE_AUTH_SETUP.md` §9.

**Forgot password (status 2026-12-27):** the complete flow ships —
anti-enumeration request endpoint, single-use SHA-256-hashed tokens (30-min
expiry, newest link wins), branded HTML + plain-text reset email (button,
expiry note, ignore-note), strength meter and matching validation on the
reset form, session-epoch bump that kills all previous sessions on reset.
To activate delivery: set `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` /
`SMTP_PASSWORD` / `SMTP_FROM` (and `PUBLIC_ORIGIN`) on Vercel. Until then
the login screen answers honestly that email is not configured.

---

## 4. System architecture

One FastAPI application serves the API and the static SPA; one relational
database owns all state; the scanner and AI integrations are isolated layers;
optional Redis upgrades background processing without changing the product.

```mermaid
flowchart TB
    Browser["Browser (vanilla-JS SPA)"] --> EDGE

    subgraph EDGE["Vercel Edge — platform-managed distribution<br/>global TLS · autoscaled function instances · no extra LB needed"]
        UI["aegis/static — app shell, dashboards, auth screens"]
        subgraph Vercel["Vercel serverless (Python 3.11)"]
            API["FastAPI app — aegis/api/app.py<br/>auth · projects · scans · findings · reports<br/>chat · tickets · reviews · admin · API product"]
            SEC["security.py — JWT issue/verify, RBAC deps,<br/>permission checks (server-side only)"]
            METRICS["metrics.py — /api/metrics Prometheus exposition<br/>HTTP latency histograms · job gauges · AI outcomes"]
            RL["ratelimit.py — fixed-window counters<br/>(Redis global, in-process fallback)"]
            subgraph Engine["Scanning engine — aegis/engine/"]
                RULES["53 rules · 22 languages · 43 CWEs<br/>taint tracing · scoring · exporters (SARIF/PDF)"]
            end
            AI["BYOK AI layer — provider catalog,<br/>Fernet-encrypted keys, sanitized errors, timeouts"]
            OAUTH["OAuth + GIS — Google/GitHub/Microsoft/Apple<br/>PKCE + state + JWKS validation"]
            JOBS["jobs.py — enqueue + progress tracking<br/>(DB rows are the source of truth)"]
        end
    end
    DB[("PostgreSQL / Supabase<br/>28 tables · 47 FKs · RLS deny-by-default<br/>hot paths indexed · aggregates in SQL")]
    STORE[("Transient upload staging<br/>(JOBS_DATA_DIR) — payloads discarded after analysis")]
    REDIS[("Redis (optional)<br/>queue + retry schedule + rate-limit counters<br/>never the source of truth")]
    W["Self-hosted workers — aegis/worker.py<br/>N competing consumers on one queue<br/>atomic claims · heartbeats · SIGTERM drain"]
    Google["Google / GitHub / Microsoft / Apple<br/>identity providers"]

    UI -->|"HTTPS /api/* (Bearer JWT)"| API
    API --> SEC
    API --> METRICS
    API --> RL
    SEC -->|"SQLAlchemy 2, owner role"| DB
    API --> RULES
    API --> AI
    AI -->|"TLS, user's own key, timeout"| Providers["AI providers (OpenAI-compatible)"]
    API --> OAUTH
    OAUTH --> Google
    API --> JOBS
    JOBS -.->|"only when REDIS_URL set"| REDIS
    JOBS --> DB
    W -->|"BRPOP + claim lock"| REDIS
    W -->|"persist results"| DB
    API -->|"analyse → discard"| STORE
    UI -.->|"never touches DB/services directly"| DB
```

**Component responsibilities**

| Component | What it does | Why it exists | Receives / produces | Talks to |
|---|---|---|---|---|
| **SPA** (`aegis/static`) | Renders the four role dashboards; fetches `/api/*` with Bearer tokens; renders GIS/OAuth handoffs | One codebase for all screens; server computes what each role may see | URL navigation → HTTP calls; JSON in → DOM | FastAPI only |
| **Auth & RBAC** (`aegis/security.py`) | Issues/verifies JWTs (access + refresh + session epoch), resolves role → 24 permissions server-side | Roles can never be forged or self-granted from the client | JWT → identity; role → permission booleans | DB (`users`, `role_permissions`) |
| **Backend API** (`aegis/api/*`) | ~153 routes across auth, projects, scans, findings, reports, chat, tickets, reviews, admin, API product | Single typed boundary; pydantic validation on every payload | JSON/FormData → validated models | DB, engine, AI, OAuth |
| **Database** | 28 tables; ownership cascades; attribution `SET NULL`; 66 indexes; RLS deny-by-default for REST roles | Relational integrity is the source of truth (never Redis) | SQL via SQLAlchemy | — |
| **Scanning engine** (`aegis/engine/`) | Masking → per-language rule matching → taint tracing → scoring → exporters | Deterministic core: same input, same report, offline | Extracted source files → findings + score | DB via app services |
| **Upload processing** | Zip-slip/traversal/size/binary guards; extraction to a transient dir; **payloads discarded after analysis** | Privacy by design — no source code at rest | multipart ZIP → file tree + metadata only | engine |
| **BYOK AI layer** (`aegis/ai.py`, `byok.py`) | Decrypts the user's key in-memory, builds the provider request, sanitizes failures | Users spend their own provider account; the platform never proxies AI | findings context → suggestion text | AI provider over TLS |
| **OAuth / GIS** (`aegis/api/oauth.py`) | Two Google paths (redirect PKCE + GIS ID token) + 3 more providers; verified-email linking; role always `user` on sign-up; GIS-only deployments activate the button from the public client ID alone (PR-017) | Real federated login without a second account system | provider callbacks / GIS credentials → app session | identity providers |
| **Password recovery** (`aegis/api/auth_email.py`, `mail.py`) | Anti-enumeration forgot endpoint; single-use sha256-hashed reset tokens (30 min, newest wins); branded multipart email (HTML button + plain twin); reset bumps the session epoch, killing prior sessions | Account recovery without fake deliveries; old sessions die on credential change | SMTP (optional; honest when unset) | — |
| **Background jobs** (`aegis/api/jobs.py`, `aegis/worker`) | Optional Redis queue: retries, heartbeat recovery, dead-letter, 7-day retention | Long scans shouldn't occupy a serverless invocation; inline mode is the default | scan jobs → scan results | Redis (optional), DB |

---

## 5. User workflows

### A. Registration & onboarding

```mermaid
flowchart TD
    A[Visit /app] --> B{Account?}
    B -->|new| C[Register: email + password<br/>+ account-type selection]
    B -->|returning| J[Sign in]
    C --> D{Type chosen}
    D -->|User| E[role = user]
    D -->|Developer| F["developer_requests row<br/>status = pending — no developer access yet"]
    C --> G["Email verification<br/>(when SMTP configured)"]
    J --> H{First sign-in?}
    F --> H
    E --> H
    H -->|yes| I[Onboarding wizard: profile fields]
    H -->|no| K[Authorized dashboard]
    I --> K
```

Google/GitHub/Microsoft/Apple sign-in runs the same pipeline: provider
identity → verified-e-mail match (link) or new account (role `user`) →
identical session issuance. There is no OAuth-only privilege path.

### B. Developer onboarding (approval-gated)

```mermaid
flowchart TD
    A[Signup with Developer intent] --> B["Application stored (pending)"]
    B --> C["Developer surfaces blocked<br/>(server-side checks)"]
    C --> D[Super Admin reviews request]
    D -->|approve| E["role = developer<br/>assigned-projects workspace unlocked"]
    D -->|reject| F[User may resubmit]
    D -->|info required| G[User updates profile & resubmits]
    E --> H[Reviews findings on assigned projects only]
```

### C. Project security scanning (the core loop)

```mermaid
sequenceDiagram
    autonumber
    participant U as User (SPA)
    participant API as FastAPI
    participant V as Upload guards
    participant E as Scanning engine
    participant DB as PostgreSQL

    U->>API: create project (name, language)
    API->>DB: INSERT projects (owner_id, UNIQUE(owner,slug))
    U->>API: POST /api/scans/upload (ZIP) or snippet or repo URL
    API->>V: size · MIME · zip-slip · traversal · binary checks
    V->>API: extracted tree (transient dir)
    API->>E: mask comments/strings → rule match → taint trace
    E->>E: score = f(severity, confidence) → verdict
    API->>DB: INSERT scans + findings (fingerprints, evidence) + project_files metadata
    API->>DB: UPDATE project_health_scores
    API-->>U: scan JSON (findings, severity, trace, fix hints)
    Note over V,DB: uploaded payloads are discarded after analysis — only metadata persists
```

**Verified coverage:** 53 rules across C/C++, C#, Go, Java, JavaScript,
Kotlin, PHP, Python, Ruby, Rust, Swift, TypeScript, Vue, HTML, Shell, and
config formats (JSON/YAML/TOML/INI/env) plus Terraform — 43 CWE classes.
**Detection limits are honest:** static patterns + taint tracing catch
source-reachable flows; they do not replace dynamic testing, dependency CVE
databases, or human review (see [§15](#15-limitations--roadmap)).

### D. AI-assisted analysis (BYOK)

```mermaid
flowchart LR
    A["Settings → AI Provider<br/>(choose provider + model)"] --> B["API key encrypted<br/>(Fernet) at rest"]
    B --> C["Connection test<br/>sanitized error_category"]
    C -->|ok| D[Start AI review on a scan]
    D --> E["Backend builds prompt from<br/>finding context (your key, in-memory only)"]
    E --> F[Provider response]
    F --> G["Stored as source = ai<br/>rendered 'AI suggestion · unverified'"]
    G --> H{Developer verifies}
    H -->|verified| I["verification_state = human_verified"]
    H -->|false positive| J["human_false_positive"]
```

Deterministic findings and AI suggestions live in separate records
(`ai_recommendations.source`) and separate UI treatments — scanner results
never inherit AI claims.

### E. User ↔ developer collaboration

```mermaid
flowchart TD
    A[User requests developer help on a scan] --> B["review_requests created<br/>(11-state lifecycle)"]
    B --> C[Super Admin assigns a developer]
    C --> D[Developer reviews findings]
    D --> E["Review thread + project chat<br/>(staff-only internal notes supported)"]
    E --> F[Remediation guidance / fix example]
    F --> G[User updates code & rescans]
    G --> H{Fingerprints match?}
    H -->|triaged fixed| I[Verification recorded]
    H -->|still open| D
    I --> J["Review completed<br/>finding_verifications archived"]
```

### F. Report generation

Findings → `POST /api/scans/{id}/reports {format}` → exporter renders the
stored scan state deterministically (HTML / Markdown / JSON / SARIF 2.1.0 /
PDF) → `reports` row records the generation history → download via
`/api/reports/{id}`. The CI path uses the same state via `POST /api/ci/gate`
and SARIF upload.

### G. Authentication & password recovery

```mermaid
flowchart TD
    subgraph Signin["Sign-in options"]
        A1[Email + password bcrypt] --> S[Session: access + refresh JWT<br/>+ session_epoch]
        A2["Google (GIS FedCM button)<br/>ID token → server JWKS/aud/iss/exp/nonce check"] --> S
        A3["GitHub / Microsoft / Apple<br/>OAuth code + PKCE + state cookie"] --> S
    end
    P[Forgot password] -->|SMTP configured| Q["Single-use hashed token<br/>(sha256, expires) → reset form"]
    P -->|SMTP absent| R["Honest 'email service not configured' answer"]
    Q --> T[New password → epoch bump → old sessions die]
```

---

## 6. Engineering decisions & system design considerations

Selected decisions with their reasoning and trade-offs (fuller treatment in
[`docs/database/DATABASE_DESIGN.md`](docs/database/DATABASE_DESIGN.md) and
[`docs/system-design/`](docs/system-design/)):

| Decision | Problem | Chosen approach | Reason | Trade-off |
|---|---|---|---|---|
| **Own auth system, not Supabase Auth** | Federated login without duplicating identity state | App-issued JWTs; `users` + `user_identities`; GIS/OAuth validated server-side | One identity source; RBAC and sessions stay in audited code; `auth.users` would fork user state | Platform-managed auth features (magic links, MFA UI) aren't free — self-managed |
| **Server-side RBAC only** | Clients can't be trusted with authorization | Role → 24-permission map consulted per request from `users.role`; browser never holds role claims | URL guessing / direct API calls return 403 (tested matrix) | Every request pays a permission lookup (indexed) |
| **Project isolation via ownership** | Cross-user data leakage | Every project/scan row carries `owner_id`; assignment links (`projects.assigned_to_id`, `review_requests.assigned_developer_id`) are the only developer access paths — both admin-granted | Access = ownership OR explicit assignment; nothing else | Assignment management is manual (admin action) |
| **Transient uploads** | Users' source code shouldn't persist | ZIPs analysed in a temp dir and discarded; `project_files` stores metadata only | Privacy by design; no blob column exists in the schema | Re-scanning requires re-upload |
| **BYOK with Fernet encryption** | Platform shouldn't hold AI spend or plaintext keys | Per-user key, encrypted at rest (`USER_KEY_ENCRYPTION_KEY` → HKDF from `SECRET_KEY` as fallback), refused plaintext | Cost and provider trust stay with the user | Users must configure their own provider |
| **Scanner/AI separation** | LLM output must not masquerade as scanner truth | Separate tables + `source` column + distinct UI labels + explicit human verification state | Auditability of every finding's provenance | Two data paths to maintain |
| **Optional Redis, DB-first** | Serverless can't run long jobs, but infra shouldn't be required | Inline scan mode by default; `REDIS_URL` enables queue + worker + distributed rate limits; **DB is always the source of truth** | Zero-infra local dev and small deployments; scale when needed | Two execution paths to test (both are) |
| **Crash-proof boot** | A bad `DATABASE_URL` 500s every serverless route | `_init_engine()` probes at import; on failure falls back to SQLite + reports `database_fallback` reason in `/api/health` | Config mistakes become visible warnings, not outages (incident-tested) | Requests on the fallback DB see empty data until repaired |
| **Migration parity, two paths** | Dev boot (`create_all`) vs prod migrations can drift | `scripts/schema_manifest.py` renders model DDL; catalog diff vs live Supabase verified 0-drift; agreement pinned by test | Fresh installs and production converge to the same schema | Extra tooling to keep honest |
| **RLS deny-by-default** | Supabase REST surface must never leak data | RLS enabled on all 29 tables, no policies for anon/authenticated (app authorizes as owner) | Defense in depth behind server-side authz | Direct-to-Postgres clients would see nothing (deliberate) |

**Error handling posture:** failed scans surface per-finding and job-level
errors; AI failures are categorized (`error_category`) never leaked raw;
OAuth failures redirect with safe messages (no internals); `/api/health`
never crashes on DB hiccups. **Scalability (current truth):** the bottleneck
is scan CPU on serverless; the escape hatch implemented is the Redis worker
path — horizontal API scaling is inherent to serverless, DB scaling is
Supabase's domain. Nothing beyond that is claimed as implemented.

---

## 7. Database design and data flow

PostgreSQL 17 (Supabase project) in production configuration; SQLite for
local dev/tests. **28 modeled tables** (+1 legacy `admins` kept, RLS-walled):
47 foreign keys with explicit `ON DELETE` actions, 10 unique constraints,
8 CHECK domains, 2 native enums, 66 indexes, `updated_at` triggers, RLS
deny-by-default on every table. Verified zero drift against the models —
method and evidence: [`docs/database/DATABASE_TEST_REPORT.md`](docs/database/DATABASE_TEST_REPORT.md).

```mermaid
erDiagram
    users ||--o{ user_identities : "OAuth/GIS links (CASCADE)"
    users ||--o| developer_requests : "application (UNIQUE, CASCADE)"
    users ||--o{ projects : "owns (CASCADE)"
    users ||--o{ scans : "runs (CASCADE)"
    users ||--o| user_ai_provider_configs : "BYOK config (1:1)"
    projects ||--o{ scans : "contains (CASCADE)"
    projects |o--o| users : "assigned_to_id (SET NULL — admin-granted)"
    scans ||--o{ findings : "produces (CASCADE)"
    scans ||--o{ reports : "history (CASCADE)"
    scans ||--o{ ai_recommendations : "AI suggestions (CASCADE)"
    scans |o--o{ scan_jobs : "queue state (SET NULL)"
    review_requests ||--o{ finding_verifications : "verdicts (CASCADE)"
    findings ||--o{ finding_verifications : "per-review UNIQUE"
    review_requests ||--o{ review_messages : "thread (CASCADE)"
    projects ||--o{ project_messages : "chat (CASCADE)"
    support_tickets ||--o{ ticket_messages : "thread (CASCADE)"
    users |o--o{ findings : "verified_by (SET NULL)"
    users ||--o{ support_tickets : "creates (CASCADE)"
    users ||--o{ api_keys : "API product (CASCADE)"
    api_keys ||--o{ api_request_log : "usage (SET NULL)"
    users ||--o{ system_notifications : "feed (CASCADE)"
    users |o--o{ system_logs : "actor (SET NULL)"
    role_permissions {
        varchar role
        varchar permission
    }
    users {
        varchar_32 id PK
        varchar email UK
        userrole role "super_admin|admin|developer|support|user"
        boolean onboarding_completed
        integer session_epoch
    }
    scans {
        varchar_32 id PK
        varchar_32 project_id FK
        scanstatus status
        integer score
        varchar grade
    }
    findings {
        varchar_32 id PK
        varchar_32 scan_id FK
        varchar severity "CHECK domain"
        varchar verification_state
        varchar_32 fingerprint "triage across rescans"
    }
```

The complete 28-entity diagram with every column and cardinality:
[`docs/database/ER_DIAGRAM.md`](docs/database/ER_DIAGRAM.md). Security
posture: [`docs/database/RLS_SECURITY.md`](docs/database/RLS_SECURITY.md);
migrations & parity tooling:
[`docs/database/DATABASE_MIGRATIONS.md`](docs/database/DATABASE_MIGRATIONS.md).

**Ownership model:** user → projects/scans/findings/reports/tickets cascade
on account deletion (single-DELETE GDPR-style); attribution links (`SET NULL`)
preserve history when staff accounts change.

---

## 8. API architecture

One FastAPI app, ~153 routes, pydantic-validated payloads, Bearer JWT auth,
server-side permission checks per route. Full reference with request/response
shapes: [`docs/05-api-reference.md`](docs/05-api-reference.md). Categories
(with representative endpoints — not an exhaustive dump):

<details>
<summary><strong>Endpoint categories (expand)</strong></summary>

| Category | Representative routes | Auth | Notes |
|---|---|---|---|
| **Authentication** | `POST /api/auth/register` · `POST /api/auth/login` · `POST /api/auth/refresh` · `POST /api/auth/logout-all` · `PATCH /api/auth/profile` · `PATCH /api/auth/onboarding` | public → Bearer | Refresh rotation; `logout-all` bumps `session_epoch` |
| **Federated sign-in** | `GET /api/auth/oauth/providers` · `GET /api/auth/oauth/{provider}` · `GET /api/auth/oauth/{provider}/callback` · `POST /api/auth/oauth/exchange` · `GET /api/auth/google/gis-nonce` · `POST /api/auth/google/gis` | public | 503 honestly when a provider is unconfigured; single-use exchange codes |
| **Email flows** | `POST /api/auth/forgot` · `POST /api/auth/reset` · `POST /api/auth/verify` · `POST /api/auth/verify/resend` · `POST /api/auth/change-password` · `POST /api/auth/developer-request[/resubmit]` | public/Bearer | Reset tokens stored hashed; SMTP-less deployments answer honestly |
| **Projects** | `GET/POST /api/projects` · `GET/PATCH/DELETE /api/projects/{id}` · `GET /api/projects/{id}/health` · `GET/POST /api/projects/{id}/messages` | Bearer + ownership/assignment | Chat is participant-checked server-side |
| **Scans & findings** | `POST /api/scans/snippet` · `POST /api/scans/upload` · `POST /api/scans/repo` · `GET /api/scans/{id}` · `GET /api/scans/{id}/export?format=` · `PATCH /api/findings/{id}` | Bearer + ownership | ZIP guards before extraction; export = html/md/json/sarif/pdf |
| **Reports** | `POST /api/scans/{id}/reports` · `GET /api/reports` · `GET /api/reports/{id}` | Bearer | Deterministic re-render from stored state |
| **AI (BYOK)** | `GET/DELETE /api/ai-provider/config` · `POST /api/ai-provider/test` · `POST /api/scans/{id}/ai-review` · `GET /api/ai/status` | Bearer | Key never returned by any endpoint; hourly limits |
| **Reviews (developer loop)** | `POST /api/scans/{id}/review-request` · `POST /api/reviews/{id}/assign` · `POST /api/reviews/{id}/findings/{fid}/verdict` · `POST /api/reviews/{id}/status` | Bearer + role | 11-state machine enforced server-side |
| **Support** | `GET /api/tickets` · `POST /api/tickets` · `PATCH /api/tickets/{id}/status` · `GET /api/support/ai-tickets` | Bearer + scoped role | Support sees routed tickets + sanitized diagnostics only |
| **Administration** | `GET /api/admin/users` · `POST/PATCH/DELETE /api/admin/users[/{id}]` · `GET/POST /api/admin/developer-requests` · `PATCH /api/admin/platform` · `GET /api/admin/logs` · `GET /api/admin/health` | `users.*` permissions (Super Admin for roles) | Delete safeguards: never self, never last admin |
| **API product** | `GET/POST /api/v1/keys` · `DELETE /api/v1/keys/{id}` · `POST /api/v1/scans/snippet` · `GET /api/v1/usage` | `X-API-Key` | Keys stored sha256-hashed; request log for usage |
| **CI & meta** | `POST /api/ci/gate` · `GET /api/health` · `GET /api/metrics` · `GET /api/rules` · `GET /api/languages` | mixed | Gate enforces `max-critical` / `min-score` policy |

</details>

Common error contract: `401` unauthenticated · `403` authenticated but
unauthorized (role/ownership) · `404` for foreign resources (existence not
leaked) · `422` pydantic validation · `429` rate limits · safe `detail`
messages (no stack traces, no internals).

---

## 9. Security engineering

Posture summary — every claim here is enforced in code and exercised by
tests (matrix: [`tests/test_rbac_matrix.py`](tests/test_rbac_matrix.py),
[`tests/test_super_admin_rbac.py`](tests/test_super_admin_rbac.py),
OAuth/GIS: [`tests/test_oauth.py`](tests/test_oauth.py)):

<details>
<summary><strong>Controls by attack class (expand)</strong></summary>

| Threat | Control |
|---|---|
| Broken access control / cross-user leakage | Ownership checks on every project/scan/report/chat route; foreign resources 404; developer access only via admin-granted assignment links |
| Role escalation | Roles change exclusively on Super-Admin endpoints; OAuth/GIS always assigns `user`; profile endpoints never accept role fields; role grants are audit-logged |
| Privilege via federated login | GIS/OAuth identity resolved server-side (JWKS signature, audience, issuer, expiry, nonce, verified email) → same RBAC as passwords |
| Account takeover via OAuth linking | E-mail auto-link requires **provider-verified** e-mail; unverified → rejected |
| Insecure uploads | Size caps (`MAX_UPLOAD_MB`/`MAX_REPO_MB`), MIME sniffing, zip-slip & path-traversal guards, binary exclusion, extraction size/time budgets |
| Source-code exposure | No blob columns; payloads discarded post-scan; buckets (when used) private with owner-prefix policies; no public URLs |
| Secret leakage | Client secrets server-side only; BYOK keys Fernet-encrypted (plaintext refused); API keys & reset tokens stored sha256; `/api/health` never exposes internals; GIS providers payload exposes only the public client id; secret-scan + pip-audit in CI |
| SQL injection | SQLAlchemy expression layer exclusively (no string SQL) |
| XSS | SPA renders user data as text; finding code shown in escaped containers |
| CSRF | Bearer-token API (no ambient cookies); OAuth state in HttpOnly SameSite cookie + constant-time compare; GIS nonce binding |
| Session abuse | Refresh rotation; `session_epoch` invalidates old sessions on password change / logout-all; single-use OAuth exchange codes (60 s) |
| Unsafe errors | Central handlers; user-facing messages sanitized (`error_category`); internals never returned |
| Broken rate limits | Login/AI/provider-test limits (in-process, or Redis-distributed when enabled) |
| DB surface abuse | RLS enabled on all 29 tables, deny-by-default for REST roles; `CREATE` revoked from anon/authenticated |

</details>

**Threat-model overview (assets → actors → surfaces → controls):**

```mermaid
flowchart LR
    subgraph Assets["Assets"]
        A1["Source-code uploads (transient)"]
        A2["Findings & reports"]
        A3["Credentials: passwords, BYOK keys, API keys"]
        A4["Role & permission state"]
    end
    subgraph Actors["Threat actors"]
        T1["Anonymous internet user"]
        T2["Authenticated user (other tenant)"]
        T3["Malicious 'developer' applicant"]
        T4["Compromised provider account"]
    end
    subgraph Surfaces["Attack surfaces"]
        S1["/api/* routes"]
        S2["Upload pipeline (ZIP)"]
        S3["OAuth/GIS callbacks"]
        S4["Supabase REST surface"]
    end
    subgraph Controls["Controls"]
        C1["Server-side RBAC + ownership checks"]
        C2["Upload guards (zip-slip/size/MIME)"]
        C3["JWKS validation + nonce + PKCE + state"]
        C4["RLS deny-by-default + revoked CREATE"]
        C5["bcrypt/Fernet/sha256 at rest"]
    end
    T1 --> S1
    T2 --> S1
    T3 --> S1
    T4 --> S3
    S1 --> C1
    S2 --> C2
    S3 --> C3
    S4 --> C4
    C1 -.protects.-> A2
    C2 -.protects.-> A1
    C5 -.protects.-> A3
    C1 -.protects.-> A4
```

**Known limitations (not vulnerability-free):** static analysis cannot prove
absence of vulnerabilities; no MFA yet; rate limits are per-instance without
Redis; email deliverability depends on the owner's SMTP setup. Up-to-date
list: [`docs/KNOWN_LIMITATIONS.md`](docs/KNOWN_LIMITATIONS.md).

---

## 10. Technology stack — verified only

Every item below is pinned in a manifest, imported by the code, and/or
exercised by CI. Nothing is listed because a config file exists.

| Layer | Technology | Where verified | Purpose |
|---|---|---|---|
| Backend | Python 3.11+, FastAPI 0.168, Starlette, Pydantic 2 (+ settings) | `requirements.txt`, `aegis/api/` | HTTP API, validation, configuration |
| Data access | SQLAlchemy 2.0 (2.0-style models), psycopg2-binary | `aegis/db.py` | ORM, schema, engine fallback |
| Database | PostgreSQL 17 (Supabase) prod · SQLite dev/tests | `supabase/migrations/`, `aegis/config.py` | Source of truth |
| AuthN | python-jose (JWT), bcrypt, python-multipart | `aegis/security.py`, `aegis/api/oauth.py` | Sessions, password hashing, multipart |
| Federated login | Google Identity Services (client lib), OAuth2/OIDC (Google, GitHub, Microsoft, Apple) | `aegis/api/oauth.py`, `aegis/static/js/app.js` | Sign-in |
| Crypto | cryptography 51 (Fernet, ES256 for Apple) | `aegis/crypto.py`, `aegis/byok.py` | BYOK keys at rest, Apple secret JWT |
| Frontend | Vanilla JS SPA + custom CSS design system (no framework) | `aegis/static/` | Zero-build browser app served by the same app |
| Scanning | Custom engine (rules, taint tracer, scorer, exporters) | `aegis/engine/` | Deterministic SAST, SARIF/PDF |
| AI | httpx against OpenAI-compatible endpoints (BYOK) | `aegis/ai.py`, `aegis/byok.py` | User-keyed AI explanations |
| Background jobs | redis 8 (optional) + worker | `aegis/worker`, `docs/REDIS_ARCHITECTURE.md` | Queue, retries, dead-letter |
| Repo fetching | dulwich (pure-Python git client) | `aegis/` repo-fetch path | Clone public repos without a git binary |
| Deployment | Vercel serverless (`api/index.py`, `vercel.json`: fra1, maxDuration 300) | `vercel.json` | Hosting |
| Infra code | Dockerfile + compose, Kubernetes manifests, Terraform (Upstash/Vercel modules) | `docs/INFRASTRUCTURE.md` | **Present & CI-validated; not confirmed deployed in production** — classified honestly |
| CI | GitHub Actions — 10 suites (tests, ruff, pip-audit, secret scan, Docker smoke, Redis+worker integration, jsdom UI harnesses, Terraform/K8s validation, dogfooding self-scan) | `.github/workflows/ci.yml` | Every push |
| Testing | pytest (473 tests), jsdom harnesses, E2E script | `tests/`, `deploy/e2e.py` | Quality gates |
| Monitoring | `/api/health` (incl. DB-fallback state), `/api/metrics`, structured JSON logs, request IDs | `aegis/api/app.py` | Observability |

---

## 11. Deployment & infrastructure

**Production flow:**

```mermaid
flowchart LR
    A[Commit / PR to main] --> B[GitHub Actions:<br/>10 suites must pass]
    B --> C[Vercel build:<br/>static to CDN + Python function]
    C --> D[Deploy production<br/>api/index.py → FastAPI]
    D --> E[Boot: init_db + additive schema<br/>+ RBAC seed + bootstrap accounts]
    E --> F["Verify: /api/health<br/>(status, DB, fallback flags)"]
```

- **Hosting:** Vercel (CDN for `/static/*`, one Python serverless function for
  `/api/*` and pages; region `fra1`; `maxDuration` 300 s).
- **Database:** PostgreSQL — Supabase project `ikmopfgsmifnsycpbtfe` holds the
  parity-verified schema (12 migrations); production wiring and the cutover
  runbook: [`docs/database/DATABASE_MIGRATIONS.md` §4](docs/database/DATABASE_MIGRATIONS.md#4-production-wiring-the-one-remaining-operator-step).
- **Background mode:** set `REDIS_URL` and run `python -m aegis.worker`
  (Docker Compose or K8s) → queued scans with retries/heartbeats; unset →
  inline scans, unchanged product.
- **Infra code (honest classification):** Docker, Compose, Kubernetes
  manifests, and Terraform modules exist and are validated in CI; per
  [`docs/INFRASTRUCTURE.md`](docs/INFRASTRUCTURE.md) they are validated
  tooling — production runs on Vercel + managed Postgres, and no claim is
  made that K8s/Terraform are live.

**Environment variables** (names only — full reference:
[`docs/ENVIRONMENT_VARIABLES.md`](docs/ENVIRONMENT_VARIABLES.md)): `SECRET_KEY`,
`DATABASE_URL` / `POSTGRES_URL`, `SUPER_ADMIN_EMAIL` + `SUPER_ADMIN_PASSWORD`
(exactly one Super Admin, server-side creation), `USER_KEY_ENCRYPTION_KEY`,
optional `REDIS_URL`, `GOOGLE_CLIENT_ID[_SECRET]`, other OAuth provider
pairs, SMTP settings, size limits, `SEED_DEMO` (local evaluation only).

---

## 12. Installation & local development

**Prerequisites:** Python 3.11+, pip. *(Everything else — including the
database — is optional: no `DATABASE_URL` means zero-config SQLite.)*

```bash
# 1. Clone
git clone https://github.com/Eagle-AS0/aegisreview-ai
cd aegisreview-ai

# 2. Install
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Configure (optional — sane defaults work)
cp .env.example .env          # fill in only what you use; never commit .env

# 4. Run
python run.py                 # http://localhost:8000 · app at /app

# 5. Tests
python -m pytest              # full suite
```

First registered account on an **empty** database becomes the administrator;
or set `SUPER_ADMIN_EMAIL`/`SUPER_ADMIN_PASSWORD` in `.env` to create the
Super Admin explicitly on boot. Google sign-in locally: add your client id
(`GOOGLE_CLIENT_ID`) and register `http://127.0.0.1:8000` as an authorized
origin ([`docs/GOOGLE_AUTH_SETUP.md`](docs/GOOGLE_AUTH_SETUP.md)).

<details>
<summary><strong>Docker / Compose / background worker (optional)</strong></summary>

```bash
docker compose up                    # app + Postgres (and Redis when enabled in compose)
REDIS_URL=redis://localhost:6379/0 python -m aegis.worker   # background scan worker
```

Images are multi-stage, non-root, healthchecked ([`docs/DOCKER.md`](docs/DOCKER.md)).
</details>

<details>
<summary><strong>Troubleshooting</strong></summary>

| Symptom | Likely cause | Fix |
|---|---|---|
| `ModuleNotFoundError` on boot | dependencies not installed in the active interpreter | re-run `pip install -r requirements.txt` inside the activated venv |
| Admin panel says access denied | your account is not admin-tier on **this** database | set `SUPER_ADMIN_EMAIL`/`SUPER_ADMIN_PASSWORD` and restart (bootstrap promotes) |
| Social buttons missing | provider credentials unset | check `GET /api/auth/oauth/providers` — buttons render only for configured providers |
| Scans queue but never run | `REDIS_URL` set but no worker | start `python -m aegis.worker` or unset `REDIS_URL` (inline mode) |
| PDF export blank | headless Chromium missing | PDF export uses report rendering; see [`docs/09-troubleshooting.md`](docs/09-troubleshooting.md) |
| Port 8000 busy | another process bound | `uvicorn aegis.api.app:app --port 8001` |

More: [`docs/09-troubleshooting.md`](docs/09-troubleshooting.md).
</details>

---

## 13. Testing & quality assurance

**Automated (executed results — not projections):**

| Suite | Command | Last verified result (2026-12-25) |
|---|---|---|
| Backend/API/unit (incl. RBAC matrix, OAuth+GIS, onboarding, BYOK, database schema/cascades, PDF) | `python -m pytest` | **473 passed**, 2 warnings, ruff clean |
| Database schema & integrity | `pytest tests/test_database.py` (25) | cascades, `SET NULL`, uniques, enums, init idempotency, manifest agreement |
| Live-database probes (Supabase PG 17) | 13 SQL probes | FK/CHECK/UNIQUE/enum/NOT NULL violations, cascade & SET NULL deletes, RLS denials — all pass ([report](docs/database/DATABASE_TEST_REPORT.md)) |
| Schema parity (models ⇄ live PG) | catalog diff via `scripts/schema_manifest.py` | 0 mismatches: 284 cols, 47 FKs, 10 UQ, 66 IX |
| UI harnesses (jsdom, real SPA) | `node tests/ui/assert_app_e2e.js` | 23/23 surface + RBAC checks |
| CI | push to any branch | 10 suites green |

**Manual / production verification:** role journeys (signup → scan → triage →
review loop), admin flows, OAuth provider configuration, incident runbooks —
documented in
[`docs/AUTHENTICATION_AND_ONBOARDING_TESTS.md`](docs/AUTHENTICATION_AND_ONBOARDING_TESTS.md)
and [`docs/QA_TEST_REPORT.md`](docs/QA_TEST_REPORT.md).

**Known untested areas (stated, not hidden):** the real-Google-account
click-through on production (blocked on owner's client-id activation —
checklist in [`docs/GOOGLE_AUTH_SETUP.md` §7](docs/GOOGLE_AUTH_SETUP.md));
mobile-browser matrix; load/performance testing. No coverage percentage is
claimed.

---

## 14. Project structure

```text
aegisreview-ai/
├── aegis/
│   ├── api/            # FastAPI routers: app.py (~140 routes), oauth.py (OAuth+GIS), auth_email.py
│   ├── engine/         # deterministic scanner: rules.py (53), taint tracing, scoring, exporters, deps
│   ├── static/         # the SPA: index.html shell, js/ (app, api, ui), css/, img/
│   ├── pages/          # landing / docs pages served by the app
│   ├── db.py           # 28 SQLAlchemy models, engine init (crash-proof), RBAC seed
│   ├── security.py     # JWT issue/verify, permission dependencies
│   ├── ai.py, byok.py  # BYOK provider layer (Fernet-encrypted keys)
│   ├── crypto.py       # secret handling
│   └── worker.py       # optional Redis-backed scan worker
├── api/
│   └── index.py        # Vercel entrypoint → aegis.api.app:app
├── supabase/
│   └── migrations/     # 12 versioned SQL migrations (parity-verified)
├── scripts/
│   └── schema_manifest.py  # model→DDL manifest + live-catalog parity tool
├── tests/              # pytest suites + tests/ui jsdom harnesses + seed_ci.py
├── deploy/
│   └── e2e.py          # end-to-end checks against a running instance
├── docs/               # 30+ documents — see per-section links
│   ├── database/       # audit, design, ER diagram, RLS, storage, migrations, test report
│   ├── incidents/      # production incident + recovery reports
│   └── system-design/  # architecture deep-dives with diagrams
├── .github/workflows/  # CI (10 suites) + operator runbook workflow
├── samples/            # intentionally vulnerable demo apps for the live demo
├── screenshots/        # real product screenshots
├── vercel.json         # build + function configuration
└── requirements.txt    # pinned dependencies
```

---

## 15. Limitations & roadmap

### Current limitations (from code inspection and testing)

- Static analysis only — no dynamic testing/runtime analysis; taint tracing
  covers source-reachable flows and can miss framework- mediated sinks.
- No multi-factor authentication yet; email flows depend on owner SMTP setup.
- Rate limiting is per-instance unless `REDIS_URL` is configured.
- Support workspace is intentionally narrow (routed tickets, sanitized
  diagnostics) — by design, not a gap.
- Production database wiring to the Supabase project is a documented owner
  step (cutover runbook) — not claimed complete.
- Real-Google-account production sign-in is pending the owner's client-id
  activation and the §7 checklist.

### Future improvements (proposed — **not** implemented)

Expanded rule coverage per language · data-flow interprocedural analysis ·
dependency CVE intelligence (OSV-style) · smarter false-positive suppression ·
more AI providers and structured fix-diff generation · scan-to-scan
comparison views · richer audit-log querying · webhook/integration surface ·
worker autoscaling guidance · scheduled re-scan policies.

---

## 16. Contributing

```bash
# branch from main
git checkout -b feature/your-change
python -m pytest && python -m ruff check .   # must pass
git push origin feature/your-change          # open a PR; CI runs 10 suites
```

- **Style:** ruff-clean Python; pydantic models for every new payload;
  permission check on every new route (see the RBAC matrix test for the
  pattern); schema changes require a matching migration **and** the manifest
  agreement test.
- **Commits/PRs:** one logical change per PR; describe the *why*; CI green
  required. Main is protected — no direct pushes.
- **Bugs:** open an issue with steps + expected/actual; include `/api/health`
  output where relevant (it contains no secrets).
- **Security vulnerabilities:** please use GitHub's private security
  advisory (Security tab → Report a vulnerability) rather than a public
  issue — see [`SECURITY.md`](SECURITY.md).

---

## 17. Engineering case study: how the system was built

What follows is the reasoning recoverable from the repository itself.

**1. Problem → product.** The engine came first as a deterministic core
(53 rules, fixed severities) because "same input, same report" is the
property that makes findings *trustable* and CI-gateable. AI and human review
were then layered *around* that core as explicitly separate lenses, each with
its own storage and provenance — a direct answer to the failure mode of
AI-security tools that present generated output as ground truth.

**2. Architecture as a sequence of constrained choices.** Single FastAPI app
+ SPA (no build step) was chosen so the whole product deploys as one Vercel
function with a CDN — operationally one moving part. That constraint forced
two important designs: the crash-proof boot (a serverless cold start must
never die on configuration errors, learned from a real production incident —
[`docs/incidents/`](docs/incidents/PRODUCTION_RECOVERY_REPORT.md)) and the
optional-Redis jobs design (serverless functions can't hold long jobs, but
requiring Redis would break the zero-config promise; both paths are tested).

**3. Database as the integrity anchor.** The schema encodes the product's
rules: ownership cascades make account deletion one statement; `SET NULL`
attribution keeps audit history honest when staff churn; unique constraints
encode business invariants (one AI config per user, one application per
developer candidate, per-review verdict uniqueness). The §18 round added the
discipline that keeps models and production convergent — a manifest tool,
catalog diffs, and a CI test that fails if they diverge (12 migrations,
verified 0-drift).

**4. Security-first development.** Authorization lives server-side by
construction (the SPA has no trusted state), upload handling treats every
archive as hostile (guards run before extraction), secrets have per-type
storage rules (bcrypt / Fernet / sha256 — never reversible), and the
federated-login paths validate cryptographic identity server-side (JWKS,
audience, nonce) rather than trusting provider-echoed emails. The RBAC matrix
is a test file, not a wiki page.

**5. Trade-offs we accepted deliberately.** No frontend framework (fast
loads, but more hand-rolled UI code); SQLite dev mode (zero-config, but
enum/CHECK semantics differ — hence live-database probes); transient uploads
(privacy win, re-upload cost); admin-granted developer assignments (strict
isolation, manual overhead). Each trade-off is recorded in [§6](#6-engineering-decisions--system-design-considerations)
rather than hidden.

**6. Testing as the definition of done.** 473 automated tests across API,
RBAC, OAuth/GIS, engine, database integrity, and UI harnesses; the dogfood
job scans AegisReview's own source in CI (SARIF uploaded) — the scanner
eats its own cooking. Where automation can't reach (real Google accounts,
production cutover), the docs say so explicitly instead of claiming green.

---

<div align="center">
<sub>Built as a portfolio-grade engineering project. MIT licensed — see <a href="LICENSE">LICENSE</a>.</sub>
</div>
