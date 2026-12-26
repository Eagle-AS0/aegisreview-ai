# Module map — AegisReview AI

Complete inventory of application modules, verified against the codebase
(route counts grepped from the source; engine numbers from the rule
registry). For deeper detail see [`01-architecture.md`](01-architecture.md),
[`06-scanning-engine.md`](06-scanning-engine.md) and
[`REDIS_ARCHITECTURE.md`](REDIS_ARCHITECTURE.md).

Totals: **150 API routes** (141 in `app.py`, 9 across the OAuth/email
routers) · **53 deterministic rules** across **22 languages** mapped to
**43 CWE classes** · **28 DB tables** · **20 SPA views**.

---

## 1. Frontend — `aegis/static/` (vanilla-JS SPA, no framework)

| # | Module | Role |
|---|---|---|
| 1 | `index.html` + `js/app.js` | SPA shell — 20 views, role-based sidebar, URL routing (`/app/<slug>`, `/admin`, `/settings/ai-provider`); `go()` refuses cross-role views so a URL cannot escape RBAC |
| 2 | `js/api.js` | API client — token storage, refresh, endpoint wrappers |
| 3 | `js/ui.js` | Shared UI primitives — toasts, badges, modals, skeletons |
| 4 | `landing.html` + `js/landing.js` | Public marketing pages |
| 5 | `js/demo.js` | Anonymous live demo scan (ephemeral, nothing persisted) |
| 6 | `admin.html` / `superadmin.html` | Standalone admin panels (deep-link entries; same API, same authz) |
| 7 | `js/api-product.js` | Public API product documentation page |
| 8 | `css/tokens.css` + `css/app.css` | Design tokens + stylesheet (dark/light themes) |

**Boot workflow:** `boot()` → `oauth/providers` (social buttons render only
when configured server-side) → `jobsStatus()` (queue UI only when enabled) →
`auth/me` restores the session → `showApp()` → `routeFromLocation()` →
`go()` view guard → one-time onboarding for first-time accounts.

## 2. API layer — `aegis/api/`

| # | Module | Role |
|---|---|---|
| 9 | `app.py` | 141 routes: auth · projects (6) · scans (10) · reports (3) · reviews (12) · chat (3) · tickets (7) · support (6) · notifications (3) · developer (4) · admin (29) · AI (9) · jobs (4) · insights/meta (4) · CI gate (1) · v1 public API (8) |
| 10 | `oauth.py` | Google/GitHub/Microsoft/Apple redirect flow (PKCE + signed state cookie, 60 s code exchange) and Google Identity Services ID-token path (server-side JWKS RS256 validation, aud/iss/exp, 5-min signed nonce, `email_verified` required) |
| 11 | `auth_email.py` | Email verification + forgot/reset password — single-use hashed tokens, expiry |
| 12 | `mail.py` | SMTP sending; degrades gracefully when SMTP is unconfigured |
| 13 | `schemas.py` | Pydantic request/response models (the API contract) |

**OAuth linking workflow:** `find_or_create_user` — link by (provider, sub)
→ link by verified email → otherwise create a new USER account. OAuth
profiles never assign roles.

## 3. Scanning engine — `aegis/engine/` (pure layer, no DB access)

| # | Module | Role |
|---|---|---|
| 14 | `rules.py` | 53 deterministic rules (AST + regex hybrids) → 43 CWE classes |
| 15 | `languages.py` | 22 language specs; test/vendored-dir exclusions; binary & size guards |
| 16 | `analyzer.py` | Per-file analysis, taint tracing (source→sink, confirmed vs potential), 0–100 score + grade |
| 17 | `sanitizers.py` | Masks strings/comments before matching (false-positive control) |
| 18 | `deps.py` | Dependency analysis (unpinned / open-ended version ranges) |
| 19 | `baselines.py` | Baseline diffing — only *new* findings block CI |
| 20 | `policy.py` | CI policy evaluation (`max-critical 0`, `min-score 80`) |
| 21 | `exporters.py` | SARIF 2.1.0 / HTML / PDF / Markdown / JSON generators |

**Scan workflow:** request → auth scoping → language validation → payload
caps → analyze → persist with per-finding fingerprints (stable across
rescans) → response. **Repository scan:** URL allowlist (GitHub/GitLab/
Bitbucket/Codeberg) → `git clone --depth 1`, symlinks disabled → tests/docs
excluded → analyse → clone deleted. With Redis configured, uploads become
queued jobs instead of inline work.

## 4. Background processing

| # | Module | Role |
|---|---|---|
| 22 | `jobs.py` | Scan-job queue — **DB is the source of truth** (`scan_jobs` rows); Redis holds only the queue entry, retry schedule and per-job lock |
| 23 | `worker.py` | Worker process — N competing consumers, atomic claims (`SET NX EX` + status check), heartbeats, retry ZSET, dead-letter (`dead` status), SIGTERM drain |

**Queue workflow:** upload → row `queued` → `LPUSH` → worker `BRPOP` →
claim → scan → persist → complete + artifacts deleted. Stale-heartbeat jobs
are requeued by the reconciler; a Redis restart loses nothing (rows are
re-enqueued).

## 5. Platform / cross-cutting — `aegis/`

| # | Module | Role |
|---|---|---|
| 24 | `db.py` | 28 tables, 47 FKs, hot paths indexed; enums for roles/statuses |
| 25 | `security.py` | JWT issue/verify (with `session_epoch` revocation), bcrypt hashing, RBAC dependencies, permission checks |
| 26 | `config.py` | Pydantic settings, env-driven |
| 27 | `crypto.py` | Fernet encryption for BYOK API keys — plaintext never stored |
| 28 | `redis_client.py` | Namespaced connection; graceful degradation when Redis is absent |
| 29 | `ratelimit.py` | Fixed-window rate limits — Redis `INCR+EXPIRE` globally, in-process fallback |
| 30 | `metrics.py` | Prometheus exposition at `/api/metrics` — latency histograms, job gauges, AI outcome counters |
| 31 | `byok.py` | BYOK provider-config storage (encrypted keys, sanitized error categories) |
| 32 | `ai.py` | OpenAI-compatible calls with timeouts and per-user hourly caps; output is `source=ai`, never merged into deterministic verdicts |
| 33 | `providers.py` | Provider/model catalog |
| 34 | `reviews.py` | 11-state human-verification lifecycle (server-enforced) |
| 35 | `repofetch.py` | Repository clone + safety guards |

## 6. DevOps / CI (repository-level)

| # | Component | Role |
|---|---|---|
| 36 | `.github/workflows/ci.yml` | 10 suites: lint/type, tests, engine smoke, dogfood SARIF scan, pip-audit/secrets, real-Redis worker integration, jsdom UI harnesses, Docker smoke, Terraform/K8s validation |
| 37 | `.github/workflows/fix-vercel-deployment.yml` | Production deploy runbook (dispatch inputs only — no plaintext secrets in chat/repo) |
| 38 | `.github/workflows/capture-screenshots.yml` | Real product screenshots via preinstalled Chrome (`channel="chrome"`) |
| 39 | `.github/workflows/loadtest.yml` | k6 load tests against ephemeral Postgres+Redis staging — never production |
| 40 | `Dockerfile`, `k8s/`, `terraform/` | Self-hosted options (validated in CI, optional — Vercel is the primary deploy) |

---

## Key end-to-end workflows

1. **Signup → onboarding:** register (role `user`; developer signup = PENDING
   application) → email verify → 4-step onboarding → dashboard. Developer
   approval happens exclusively in the admin console.
2. **Login:** email/bcrypt or OAuth → JWT access+refresh → SPA boot.
3. **Scan → remediation:** new scan → findings (taint trace, fix examples) →
   triage (open/fixed/ignored/false-positive) → report export → optional
   human review → developer verdict recorded under their name.
4. **CI gate:** pipeline POSTs to `/api/ci/gate` → `200 pass` / `409 fail`
   with reasons + top risks.
5. **Deploy:** push → CI (10 suites) → deploy runbook → Vercel →
   `/api/health` verification.
