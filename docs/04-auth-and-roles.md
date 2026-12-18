# 04 — Authentication, authorization and roles

## Authentication (who are you?)

- **Register / login** — `POST /api/auth/register`, `POST /api/auth/login`.
  Passwords are hashed with **bcrypt**; plaintext is never stored.
- **Sessions are JWTs**:
  - *Access token* — short-lived (`ACCESS_TOKEN_MINUTES`, default 12 h),
    sent as `Authorization: Bearer …` on every API call.
  - *Refresh token* — long-lived (`REFRESH_TOKEN_DAYS`, default 14 d),
    exchanged at `POST /api/auth/refresh`.
  - Signed with `SECRET_KEY` (see [07 — Deployment](07-deployment.md)).
- The frontend keeps both tokens in `localStorage` and attaches the access
  token automatically (`AegisAPI` in `static/js/api.js`). Logout clears them
  client-side.
- **Profile** — `GET /api/auth/me`, `PATCH /api/auth/profile`.

## Authorization (what may you do?)

Authorization is enforced in **two independent layers**. Both must allow the
action; the server layer cannot be bypassed by manipulating the browser.

### Layer 1 — server (authoritative)

Every `/api/*` route declares its requirements through FastAPI dependencies in
`aegis/api/app.py` / `aegis/security.py`:

1. **Authentication** — valid JWT, user still exists and is active.
2. **Role gate** — e.g. `/api/admin/*` requires `role == admin` (else `403`).
3. **Resource ownership** — scans/projects/tickets must belong to the caller
   (or the caller must be admin, or the *assigned developer* — see below).

Permission summary:

| Capability | admin | user | developer | support |
|---|---|---|---|---|
| Manage users & roles, system activity, admin overview | ✅ | ❌ | ❌ | ❌ |
| Create/assign projects (`PATCH /api/projects/{id}` assign) | ✅ | ❌ | ❌ | ❌ |
| Admin reports history (`/api/admin/reports`) | ✅ | ❌ | ❌ | ❌ |
| Upload & scan (snippet/ZIP/repo), delete own scans | ✅ | ✅ | ✅ | ✅ |
| Read scans/projects | own | own | **assigned only** | ❌ |
| Triage findings | ✅ | own scans | assigned scans | ❌ |
| Generate/download reports | ✅ | own scans | assigned scans | ❌ |
| Open & reply to tickets | ✅ | own tickets | own tickets | **all tickets** |
| Change ticket status (respond/forward/close) | ✅ | ❌ | ❌ | ✅ |
| Notifications, rules catalog, languages, stats, AI status | ✅ | ✅ | ✅ | ✅ |

### Layer 2 — frontend URL guard (UX only)

The SPA never trusts the URL. `allowedViews(role)` is computed from that
role's sidebar (`ROLE_NAV`), plus utility pages (profile, notifications,
scan). On every navigation (including manual URL entry and back/forward):

- a page outside the role's set → redirect to the role's home
  (`/app/admin`, `/app/developer`, `/app/support`, `/app/overview`);
- the sidebar is rebuilt from the role, so navigation never *offers*
  another role's pages.

This layer only improves UX — even if someone edits the URL, Layer 1 still
returns `403` for any real data.

## The four roles

Stored in `users.role` (enum `UserRole`):

| Role | Home | Purpose |
|---|---|---|
| **admin** | `/app/admin` | Platform operations: users, roles, projects, reports, activity, tickets, statistics |
| **user** | `/app/overview` | Customer workspace: upload, scan, findings, reports, tickets |
| **developer** | `/app/developer` | Delivery workspace: only projects *assigned by an admin*, their findings and remediation guidance |
| **support** | `/app/support` | Ticket desk: all tickets, replies, status transitions, notifications |

## Role management

- An **admin** changes roles from *Admin console → Users & roles*:
  `PATCH /api/admin/users/{id}` with `{"role": "developer"}` etc.
- The API validates the target is an active user and the role is one of the
  four enum values.
- Every change is written to `system_logs` (`user.role_changed`) and appears
  in *System activity*.
- Role changes take effect on the target's next token/me refresh — the
  frontend re-reads `/api/auth/me` on load and rebuilds the rail accordingly.
