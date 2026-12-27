# APPLICATION ROUTE INVENTORY (2026-12-27)

Generated from the live FastAPI app object (`app.routes`) plus SPA page
definitions in `aegis/static/js/app.js` (`PAGES`). Regenerate after route
changes.

## SPA / page routes (browser-facing)

Public: `/`, `/app`, `/login`, `/features`, `/security-guide`,
`/how-it-works`, `/demo`, `/api` (docs), `/admin`, `/superadmin`,
`/terms`, `/privacy` (see `aegis/pages/` + static mounts).

Authenticated SPA views (`/app/<slug>`, role-gated in `allowedViews`):
dashboard, scan, findings, projects, project detail, reports, reviews,
tickets, ticket desk, aisupport, chat, notifications, profile,
aiprovider, apikeys, rules, api, help, admin, developer, support,
onboarding, languages (admin), users (admin). Slug map: `SLUG` in `app.js`
(`dashboard→overview`, `aiprovider→settings/ai-provider`, `aisupport→ai-support`).
Unauthorized roles are redirected to their role home; the **server**
re-checks every API call (UI gating is cosmetic).

## API routes

Total API routes: **136** (generated from the live FastAPI app object).

### admin (36)

| Method(s) | Path |
|---|---|
| GET | `/api/admin/api-customers` |
| GET | `/api/admin/api-keys` |
| DELETE | `/api/admin/api-keys/{key_id}` |
| GET | `/api/admin/api-usage` |
| GET | `/api/admin/developer-requests` |
| GET | `/api/admin/developer-requests/summary` |
| GET | `/api/admin/developer-requests/{request_id}` |
| POST | `/api/admin/developer-requests/{request_id}/approve` |
| POST | `/api/admin/developer-requests/{request_id}/info-required` |
| POST | `/api/admin/developer-requests/{request_id}/permissions` |
| POST | `/api/admin/developer-requests/{request_id}/reactivate` |
| POST | `/api/admin/developer-requests/{request_id}/reject` |
| POST | `/api/admin/developer-requests/{request_id}/revoke-permissions` |
| POST | `/api/admin/developer-requests/{request_id}/suspend` |
| GET | `/api/admin/diagnostics` |
| GET | `/api/admin/findings` |
| GET | `/api/admin/health` |
| POST | `/api/admin/languages` |
| DELETE | `/api/admin/languages/{language_id}` |
| PATCH | `/api/admin/languages/{language_id}` |
| GET | `/api/admin/logs` |
| GET | `/api/admin/overview` |
| GET | `/api/admin/platform` |
| PATCH | `/api/admin/platform` |
| GET | `/api/admin/projects` |
| DELETE | `/api/admin/projects/{project_id}` |
| GET | `/api/admin/reports` |
| GET | `/api/admin/roles` |
| GET | `/api/admin/scans` |
| DELETE | `/api/admin/scans/{scan_id}` |
| GET | `/api/admin/settings` |
| GET | `/api/admin/tickets` |
| GET | `/api/admin/users` |
| POST | `/api/admin/users` |
| DELETE | `/api/admin/users/{user_id}` |
| PATCH | `/api/admin/users/{user_id}` |

### ai (9)

| Method(s) | Path |
|---|---|
| DELETE | `/api/ai-provider/config` |
| GET | `/api/ai-provider/config` |
| PUT | `/api/ai-provider/config` |
| GET | `/api/ai-provider/diagnostics` |
| POST | `/api/ai-provider/test` |
| GET | `/api/ai/providers` |
| GET | `/api/ai/status` |
| POST | `/api/scans/{scan_id}/ai-review` |
| GET | `/api/scans/{scan_id}/recommendations` |

### auth (15)

| Method(s) | Path |
|---|---|
| POST | `/api/account/delete-request` |
| POST | `/api/auth/change-password` |
| GET | `/api/auth/developer-request` |
| POST | `/api/auth/developer-request` |
| POST | `/api/auth/developer-request/resubmit` |
| GET | `/api/auth/identities` |
| POST | `/api/auth/identities/unlink` |
| POST | `/api/auth/login` |
| POST | `/api/auth/logout-all` |
| GET | `/api/auth/me` |
| PATCH | `/api/auth/onboarding` |
| POST | `/api/auth/onboarding/complete` |
| PATCH | `/api/auth/profile` |
| POST | `/api/auth/refresh` |
| POST | `/api/auth/register` |

### chat (3)

| Method(s) | Path |
|---|---|
| GET | `/api/chat/unread` |
| GET | `/api/projects/{project_id}/messages` |
| POST | `/api/projects/{project_id}/messages` |

### ci (1)

| Method(s) | Path |
|---|---|
| POST | `/api/ci/gate` |

### developer (4)

| Method(s) | Path |
|---|---|
| GET | `/api/developer/ai-diagnostics` |
| GET | `/api/developer/ai-support` |
| GET | `/api/developer/ai-support/{ticket_id}` |
| GET | `/api/developer/review-queue` |

### insights (2)

| Method(s) | Path |
|---|---|
| GET | `/api/rules` |
| GET | `/api/stats` |

### jobs (4)

| Method(s) | Path |
|---|---|
| GET | `/api/jobs` |
| GET | `/api/jobs/status` |
| GET | `/api/jobs/{job_id}` |
| POST | `/api/scans/jobs` |

### languages (1)

| Method(s) | Path |
|---|---|
| GET | `/api/languages` |

### meta (6)

| Method(s) | Path |
|---|---|
| GET | `/api` |
| GET | `/api-product` |
| GET | `/api/demo` |
| GET | `/api/demo/report` |
| GET | `/api/health` |
| GET | `/api/metrics` |

### notifications (3)

| Method(s) | Path |
|---|---|
| GET | `/api/notifications` |
| POST | `/api/notifications/read-all` |
| POST | `/api/notifications/{notification_id}/read` |

### projects (6)

| Method(s) | Path |
|---|---|
| GET | `/api/projects` |
| POST | `/api/projects` |
| DELETE | `/api/projects/{project_id}` |
| GET | `/api/projects/{project_id}` |
| PATCH | `/api/projects/{project_id}` |
| GET | `/api/projects/{project_id}/health` |

### reports (3)

| Method(s) | Path |
|---|---|
| GET | `/api/reports` |
| GET | `/api/reports/{report_id}` |
| POST | `/api/scans/{scan_id}/reports` |

### reviews (12)

| Method(s) | Path |
|---|---|
| GET | `/api/reviews` |
| GET | `/api/reviews/{review_id}` |
| POST | `/api/reviews/{review_id}/assign` |
| POST | `/api/reviews/{review_id}/cancel` |
| POST | `/api/reviews/{review_id}/complete` |
| GET | `/api/reviews/{review_id}/developers` |
| POST | `/api/reviews/{review_id}/findings/{finding_id}/verdict` |
| POST | `/api/reviews/{review_id}/message` |
| POST | `/api/reviews/{review_id}/request-info` |
| POST | `/api/reviews/{review_id}/start` |
| POST | `/api/reviews/{review_id}/status` |
| POST | `/api/scans/{scan_id}/review-request` |

### scans (9)

| Method(s) | Path |
|---|---|
| GET | `/api/findings` |
| PATCH | `/api/findings/{finding_id}` |
| GET | `/api/scans` |
| POST | `/api/scans/repo` |
| POST | `/api/scans/snippet` |
| POST | `/api/scans/upload` |
| DELETE | `/api/scans/{scan_id}` |
| GET | `/api/scans/{scan_id}` |
| GET | `/api/scans/{scan_id}/export` |

### support (6)

| Method(s) | Path |
|---|---|
| GET | `/api/support/ai-tickets` |
| GET | `/api/support/ai-tickets/{ticket_id}` |
| POST | `/api/support/ai-tickets/{ticket_id}/assign-developer` |
| POST | `/api/support/ai-tickets/{ticket_id}/message` |
| POST | `/api/support/ai-tickets/{ticket_id}/resolve` |
| GET | `/api/support/developers` |

### tickets (7)

| Method(s) | Path |
|---|---|
| GET | `/api/tickets` |
| POST | `/api/tickets` |
| GET | `/api/tickets/{ticket_id}` |
| POST | `/api/tickets/{ticket_id}/close` |
| POST | `/api/tickets/{ticket_id}/messages` |
| POST | `/api/tickets/{ticket_id}/respond` |
| PATCH | `/api/tickets/{ticket_id}/status` |

### v1 (9)

| Method(s) | Path |
|---|---|
| GET | `/api/v1/keys` |
| POST | `/api/v1/keys` |
| DELETE | `/api/v1/keys/{key_id}` |
| POST | `/api/v1/scans/snippet` |
| POST | `/api/v1/scans/upload` |
| GET | `/api/v1/scans/{scan_id}` |
| GET | `/api/v1/scans/{scan_id}/findings` |
| GET | `/api/v1/scans/{scan_id}/report` |
| GET | `/api/v1/usage` |
