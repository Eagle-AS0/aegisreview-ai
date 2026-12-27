# 05 — API reference

Base URL: `/api` · All endpoints return JSON unless noted. Authenticated
endpoints require `Authorization: Bearer <access token>`.

Legend — **Access**: who may call it (server-enforced).

## Meta

| Method & path | Access | Purpose |
|---|---|---|
| `GET /api/health` | public | Liveness + version |
| `GET /api/stats` | auth | Platform statistics (rules, languages, CWEs) |
| `GET /api/rules` | auth | Full rule catalog (53 rules) |
| `GET /api/languages` | auth | Supported analysis languages |
| `GET /api/ai/status` | auth | AI provider configuration status |

## Authentication

| Method & path | Access | Purpose |
|---|---|---|
| `POST /api/auth/register` | public | Create account (role `user`) |
| `POST /api/auth/login` | public | Returns access + refresh tokens |
| `POST /api/auth/refresh` | public (refresh token) | New access token |
| `GET /api/auth/me` | auth | Current user profile + role |
| `PATCH /api/auth/profile` | auth | Update phone/bio/full name |

## Scans

| Method & path | Access | Purpose |
|---|---|---|
| `POST /api/scans/snippet` | auth | Scan inline source (JSON: code, filename, language) |
| `POST /api/scans/upload` | auth | Scan an uploaded ZIP (multipart) |
| `POST /api/scans/repo` | auth | Scan a git repository URL (clone via dulwich/git) |
| `GET /api/scans` | auth | List own scans (admin: all) |
| `GET /api/scans/{id}` | owner / assigned dev / admin | Scan detail + findings |
| `DELETE /api/scans/{id}` | owner / admin | Delete scan |
| `GET /api/scans/{id}/export?format=…` | owner / assigned dev / admin | Export: `html`, `md`, `json`, `sarif` |
| `POST /api/scans/{id}/ai-review` | owner / assigned dev / admin + consent | Optional AI review (`503` if not configured) |
| `GET /api/scans/{id}/recommendations` | owner / assigned dev / admin | Stored AI recommendations |
| `POST /api/scans/{id}/reports` | owner / assigned dev / admin | Generate a saved report (format in body) |
| `POST /api/ci/gate` | none (stateless; per-IP rate-limited + size-capped) | CI policy gate — `200` pass / `409` fail |

## Findings

| Method & path | Access | Purpose |
|---|---|---|
| `PATCH /api/findings/{id}` | owner of scan / assigned dev / admin | Triage: status + notes |

## Projects

| Method & path | Access | Purpose |
|---|---|---|
| `POST /api/projects` | auth | Create project |
| `GET /api/projects/{id}` | owner / assigned Developer / platform admin (others 404) | One project + owner/assignment/unread fields |
| `GET /api/projects/{id}/messages` | owner / assigned Developer / platform admin (others 404) | Project chat thread; stamps `read_at` on received messages |
| `POST /api/projects/{id}/messages` | same participants | Post to project chat (empty body → 422) |
| `GET /api/chat/unread` | role-scoped | Unread chat counts per project + total |
| `GET /api/jobs/status` | public | Whether background jobs are enabled + queue depths |
| `POST /api/scans/jobs` | auth (409 unless queued mode) | Upload ZIP → queued scan job (202) |
| `GET /api/jobs` / `GET /api/jobs/{id}` | owner / admin (strangers 404) | Job status incl. attempts, error, heartbeat age |
| `GET /api/metrics` | admin | Prometheus text format (HTTP/job counters + latency) |
| `PATCH /api/auth/onboarding` (+ `/complete`) | auth | §17-D guided first-time profile setup; marks onboarding complete |
| `POST /api/auth/change-password` · `POST /api/auth/logout-all` | auth | Password change (revokes other sessions) · sign out everywhere |
| `GET /api/auth/identities` · `POST /api/auth/identities/unlink` | auth | Connected Google/GitHub accounts; unlink is lockout-safe |
| `GET /api/auth/developer-request` · `POST …/resubmit` | auth | Own developer application status and resubmission |
| `GET /api/admin/developer-requests` (+ `approve`/`reject`/`info-required`) | Super Admin | §17-C developer application review |
| `POST /api/reviews/{id}/status` | role-checked per status | Fix-loop statuses; invalid transition → 409, wrong role → 403 |
| `GET /api/projects` | auth | List visible projects (developer: assigned only) |
| `PATCH /api/projects/{id}` | **admin only** | Update name **or assign** (`assigned_to_id`, `null` to unassign) |
| `DELETE /api/projects/{id}` | owner / admin | Delete project |
| `GET /api/projects/{id}/health` | owner / assigned dev / admin | Health score series |

## Reports

| Method & path | Access | Purpose |
|---|---|---|
| `GET /api/reports` | auth | Own report history |
| `GET /api/reports/{id}` | owner / admin | Report metadata + content |

## Support tickets

| Method & path | Access | Purpose |
|---|---|---|
| `POST /api/tickets` | auth | Open a ticket |
| `GET /api/tickets` | auth | Own tickets (support/admin: all) |
| `GET /api/tickets/{id}` | participant / support / admin | Ticket + thread |
| `POST /api/tickets/{id}/respond` | participant / support / admin | Add a message |
| `PATCH /api/tickets/{id}/status` | **support / admin** | open → responded → forwarded → closed |
| `POST /api/tickets/{id}/messages` | **ticket creator only** | Creator replies (404 for others; 409 when closed); `responded` → `open` |
| `POST /api/tickets/{id}/close` | **ticket creator only** | Creator confirms resolution → `closed` (409 if already closed) |

## Notifications

| Method & path | Access | Purpose |
|---|---|---|
| `GET /api/notifications` | auth | Own notification feed |
| `POST /api/notifications/{id}/read` | auth | Mark one read |
| `POST /api/notifications/read-all` | auth | Mark all read |

## Admin (`role == admin`, else `403`)

| Method & path | Purpose |
|---|---|
| `GET /api/admin/overview` | Platform statistics for the admin dashboard |
| `GET /api/admin/users` | All users (for user/role management) |
| `PATCH /api/admin/users/{id}` | Change role / activate / deactivate / **reset password** |
| `GET /api/admin/projects` | All projects across users |
| `GET /api/admin/scans` | All scans across users |
| `GET /api/admin/reports` | All generated reports (with user info) |
| `GET /api/admin/tickets` | All tickets |
| `GET /api/admin/logs` | System activity trail |
| `POST /api/admin/languages` | Add supported language |
| `PATCH /api/admin/languages/{id}` | Enable/disable language |
| `DELETE /api/admin/languages/{id}` | Remove language |

## Pages (HTML, not API)

| Method & path | Serves |
|---|---|
| `GET /` | Landing page |
| `GET /app` and `GET /app/{page}` | SPA shell for any client-side route (unknown pages are handled by the SPA and redirected) |
| `GET /static/*` | CSS/JS assets (CDN-copied on Vercel) |

## Error format

Standard FastAPI style: `{"detail": "…"}` with proper HTTP status codes —
`401` missing/invalid token, `403` role/permission denied, `404` not found,
`409` CI gate failure, `413` upload too large, `422` validation, `503` AI not
configured.
