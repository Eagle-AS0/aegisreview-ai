# APPLICATION ROUTE INVENTORY (verified 2026-12-27, merged tree)

Generated from the live FastAPI app object on the PR #81 + main merged tree: **136 `/api` routes**. Regenerate after route changes:

```bash
python -c "from aegis.api.app import app; [print(sorted(r.methods), r.path) for r in app.routes if r.path.startswith('/api')]"
```

## (untagged) (4)

| Methods | Path |
|---|---|
| GET | `/api` |
| GET | `/api-product` |
| GET | `/api/demo` |
| GET | `/api/demo/report` |

## admin (36)

| Methods | Path |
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
| PATCH | `/api/admin/languages/{language_id}` |
| DELETE | `/api/admin/languages/{language_id}` |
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
| PATCH | `/api/admin/users/{user_id}` |
| DELETE | `/api/admin/users/{user_id}` |

## ai (9)

| Methods | Path |
|---|---|
| GET | `/api/ai-provider/config` |
| PUT | `/api/ai-provider/config` |
| DELETE | `/api/ai-provider/config` |
| GET | `/api/ai-provider/diagnostics` |
| POST | `/api/ai-provider/test` |
| GET | `/api/ai/providers` |
| GET | `/api/ai/status` |
| POST | `/api/scans/{scan_id}/ai-review` |
| GET | `/api/scans/{scan_id}/recommendations` |

## auth (15)

| Methods | Path |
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

## chat (3)

| Methods | Path |
|---|---|
| GET | `/api/chat/unread` |
| GET | `/api/projects/{project_id}/messages` |
| POST | `/api/projects/{project_id}/messages` |

## ci (1)

| Methods | Path |
|---|---|
| POST | `/api/ci/gate` |

## developer (4)

| Methods | Path |
|---|---|
| GET | `/api/developer/ai-diagnostics` |
| GET | `/api/developer/ai-support` |
| GET | `/api/developer/ai-support/{ticket_id}` |
| GET | `/api/developer/review-queue` |

## insights (2)

| Methods | Path |
|---|---|
| GET | `/api/rules` |
| GET | `/api/stats` |

## jobs (4)

| Methods | Path |
|---|---|
| GET | `/api/jobs` |
| GET | `/api/jobs/status` |
| GET | `/api/jobs/{job_id}` |
| POST | `/api/scans/jobs` |

## languages (1)

| Methods | Path |
|---|---|
| GET | `/api/languages` |

## meta (2)

| Methods | Path |
|---|---|
| GET | `/api/health` |
| GET | `/api/metrics` |

## notifications (3)

| Methods | Path |
|---|---|
| GET | `/api/notifications` |
| POST | `/api/notifications/read-all` |
| POST | `/api/notifications/{notification_id}/read` |

## projects (6)

| Methods | Path |
|---|---|
| GET | `/api/projects` |
| POST | `/api/projects` |
| DELETE | `/api/projects/{project_id}` |
| GET | `/api/projects/{project_id}` |
| PATCH | `/api/projects/{project_id}` |
| GET | `/api/projects/{project_id}/health` |

## reports (3)

| Methods | Path |
|---|---|
| GET | `/api/reports` |
| GET | `/api/reports/{report_id}` |
| POST | `/api/scans/{scan_id}/reports` |

## reviews (12)

| Methods | Path |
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

## scans (9)

| Methods | Path |
|---|---|
| GET | `/api/findings` |
| PATCH | `/api/findings/{finding_id}` |
| GET | `/api/scans` |
| POST | `/api/scans/repo` |
| POST | `/api/scans/snippet` |
| POST | `/api/scans/upload` |
| GET | `/api/scans/{scan_id}` |
| DELETE | `/api/scans/{scan_id}` |
| GET | `/api/scans/{scan_id}/export` |

## support (6)

| Methods | Path |
|---|---|
| GET | `/api/support/ai-tickets` |
| GET | `/api/support/ai-tickets/{ticket_id}` |
| POST | `/api/support/ai-tickets/{ticket_id}/assign-developer` |
| POST | `/api/support/ai-tickets/{ticket_id}/message` |
| POST | `/api/support/ai-tickets/{ticket_id}/resolve` |
| GET | `/api/support/developers` |

## tickets (7)

| Methods | Path |
|---|---|
| POST | `/api/tickets` |
| GET | `/api/tickets` |
| GET | `/api/tickets/{ticket_id}` |
| POST | `/api/tickets/{ticket_id}/close` |
| POST | `/api/tickets/{ticket_id}/messages` |
| POST | `/api/tickets/{ticket_id}/respond` |
| PATCH | `/api/tickets/{ticket_id}/status` |

## v1 (9)

| Methods | Path |
|---|---|
| POST | `/api/v1/keys` |
| GET | `/api/v1/keys` |
| DELETE | `/api/v1/keys/{key_id}` |
| POST | `/api/v1/scans/snippet` |
| POST | `/api/v1/scans/upload` |
| GET | `/api/v1/scans/{scan_id}` |
| GET | `/api/v1/scans/{scan_id}/findings` |
| GET | `/api/v1/scans/{scan_id}/report` |
| GET | `/api/v1/usage` |

SPA page routes (`/`, `/app`, `/api`, `/security-guide`, `/how-it-works`, `/features`, `/demo`, role dashboards under `/app/*`) are served by `aegis/static` via catch-all handlers in `aegis/api/app.py`; see `UI_UX_AUDIT.md` for the page-by-page audit.
