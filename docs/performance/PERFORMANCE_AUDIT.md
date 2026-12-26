# Performance audit — AegisReview AI

Date: 2026-12-26 · Measured on the `arena/38483fe4-aegisreview-ai` branch,
before/after the optimizations in the same change.

## Method (so the numbers are reproducible, not anecdotal)

* **Harness:** `scripts/perf/measure.py` (committed with this audit). Boots the
  real FastAPI app in-process against a fresh SQLite database, seeds a
  realistic active-user workload **through the public API** (12 projects,
  56 snippet scans, ~450 findings), then measures each endpoint 10 times
  (after warmup) with a SQLAlchemy `before_cursor_execute` listener counting
  every SQL statement.
* **Environment:** single process, SQLite, CI-class sandbox. Absolute
  millisecond values characterize relative cost; they are **not** production
  latency. Query counts and scaling shape are environment-independent facts.
* **Load ramp:** `scripts/loadtest/ramp_local.py` (async httpx, 8-request
  sessions: login → dashboard calls → snippet scan) plus the k6 suite in CI —
  see [`LOAD_TEST_REPORT.md`](LOAD_TEST_REPORT.md).
* **Frontend:** raw + gzip byte sizes of the shipped assets, counted boot
  requests, counted requests per view. No synthetic Lighthouse scores are
  claimed; the environment cannot run Chrome (see §I of the brief — browser
  capture runs in CI only).

## Baseline bottlenecks (measured, in order of impact)

| # | Bottleneck | Root cause | Affected feature | Measurement (baseline) |
|---|---|---|---|---|
| 1 | Dashboard stats scales linearly with scan count | `/api/stats` loaded **every** scan of the user and lazy-iterated `scan.findings` per row (`for f in s.findings`) — the classic ORM N+1 | Dashboard (every visit, every role) | **58 SQL queries** for 56 scans; p50 25.6 ms — the slowest authenticated endpoint, and it grows without bound |
| 2 | Projects list pays 3 queries per project | `_project_out` ran per-project scalar queries (latest scan, open-finding count, scan count); only the assigned-user names were batched | Projects page, developer dashboard | **38 SQL queries** for 12 projects (3N+1); p50 15.2 ms |
| 3 | Findings page = 9 heavy requests | `renderFindings` fetched 30 scan summaries then **8 full `ScanDetail` payloads** (each carrying all findings, metadata, rule breakdown) to render a 120-row list | Findings page | 9 requests, ~8 × 10 KB responses, of which <20% of bytes were used by the list |
| 4 | Login latency at high concurrency | bcrypt password verification — **intentional** (per `docs/01-architecture.md`); not a defect | Login | p50 ~275 ms single-user (harness), ~3.8 s at 60 concurrent — CPU-bound by design |
| 5 | Redis unused when not configured | Serverless Vercel deployment runs with `REDIS_URL` unset → rate limiting falls back to per-process counters, scans run inline | Rate limiting, background jobs | Configuration-dependent, not a code defect — documented in `docs/REDIS_ARCHITECTURE.md` |

Additional inspection results (no defect found, recorded for completeness):

* **Schema/indexes:** every foreign key used in filters carries `index=True`;
  `findings.severity`, `findings.rule_id`, `findings.fingerprint`,
  `findings.verification_state`, `scans.created_at`,
  `scans.project_id/owner_id`, `projects.owner_id/assigned_to_id` are indexed.
  No missing-index fix was required.
* **Static assets:** `app.js` 233 KB raw / **53 KB gzip**; `ui.js` 10 KB /
  3.9 KB; `app.css` 100 KB / 8.9 KB; `tokens.css` small. Total gzipped
  JS+CSS ≈ **70 KB** — no bundler/code-splitting change warranted; scripts
  are loaded at the end of `<body>` (non-blocking), fonts are preconnected
  with `display=swap` (no layout-shift risk from font swap blocking text).
* **Boot sequence:** an authenticated boot makes 3 API calls
  (`jobsStatus`, `oauth/providers`, `auth/me`) — all cheap (2–5 queries);
  the dashboard view parallelizes its 3 calls via `Promise.all`.
* **Homepage:** static HTML template (25 KB), **0 SQL queries**.

## Fixes applied (all in this change)

| Fix | File(s) | What changed |
|---|---|---|
| Stats aggregation in SQL | `aegis/api/app.py` `/api/stats` | Five GROUP BY queries (totals+avg, trend columns-only last 30, triage, languages, top rules) replace load-everything + lazy iteration. Response shape unchanged. |
| Project aggregates batched | `aegis/api/app.py` `_project_aggregates` + `list_projects` | Three grouped queries cover the whole list (counts, open findings, latest scan via `MAX(created_at)` subquery join). Single-project callers keep the per-project path. |
| New `GET /api/findings` | `aegis/api/app.py`, `aegis/api/schemas.py` (`FindingLiteOut`), `aegis/static/js/api.js`, `aegis/static/js/app.js` | One query returning the list columns across scans (limit ≤ 500, optional severity filter, owner/assigned-developer scoping identical to scans). UI now makes **1 request** instead of 9. |
| Load-test tooling | `scripts/loadtest/`, `.github/workflows/loadtest.yml` | k6 scenarios (baseline/ramp/spike) against an ephemeral Postgres+Redis staging instance; sandbox-friendly Python ramp; results committed back. |

Deliberately **not** changed (with reasons): bcrypt cost (security boundary),
static-asset bundling (53 KB gzip is reasonable; code-splitting a
hand-rolled SPA risks regressions with no user-visible win), RLS/authz
checks (perf work must never weaken them), SQLite→Postgres choice (already
runbooked via Supabase cutover).

## Actual improvement (same harness, same data volume, after the fixes)

| Endpoint | SQL queries before | after | p50 ms before | after |
|---|---|---|---|---|
| `GET /api/stats` | 58 | **6** | 25.6 | **8.9** (−65%) |
| `GET /api/projects` | 38 | **5** | 15.2 | **8.1** (−47%) |
| Findings page (network) | 9 requests ≈ 80 KB | **1 request ≈ 11 KB** | — | — |
| `GET /api/scans?limit=20` | 2 | 2 | 6.4 | 6.8 (unchanged, already correct) |
| `GET /` | 0 | 0 | 5.0 | 4.9 (unchanged) |
| `POST /api/auth/login` | 4 | 4 | 4.5* | 275* (*422-invalid before fix of the harness call; 275 ms is the real bcrypt cost — unchanged by design) |

Load-ramp behaviour after the fixes (sandbox, single process, SQLite):
**0 failed requests** in all three phases (steady 10-conc, concurrent 25,
spike 60); steady-phase p50 for every dashboard endpoint 36–78 ms.
Full numbers and the CI Postgres+Redis run:
[`LOAD_TEST_REPORT.md`](LOAD_TEST_REPORT.md).

## Verification

* `pytest`: 473 passed (470 pre-existing + 3 new findings-endpoint tests).
* UI harnesses: `console_check.js` ✅, `assert_ui23.js` 23/23,
  `assert_app_e2e.js` 23/23 — the SPA renders identically on the new
  single-request findings path.
* `ruff check`: clean.

## Honest limits of this audit

* Production (Vercel) latency was **not** measured from this sandbox —
  egress to `*.vercel.app` is blocked here and no numbers are invented. The
  correct production-side observability path is documented in
  [`../devops/MONITORING_ARCHITECTURE.md`](../devops/MONITORING_ARCHITECTURE.md)
  (`GET /api/metrics` is scrape-ready; Vercel Analytics for the frontend).
* GitHub Insights traffic is repository analytics, not server load — see
  §G of the same report set; the automation token cannot read the traffic
  API (403), so no traffic numbers are recorded here.
