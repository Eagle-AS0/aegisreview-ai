# Role Permission Matrix

Authorization is **server-side only** (`ROLE_PERMISSIONS` in `aegis/db.py`, FastAPI dependencies `SupportUser`, `SuperAdminUser`, `require_permission`). The browser role value is never trusted. Every row below reflects observed behaviour from the 118-check probe + feature harness (2026-12-24).

Roles: **User** · **Developer** · **Support** · **Admin** · **Super Admin** (exactly one; granting another is blocked server-side).

| Capability | User | Developer | Support | Admin | Super Admin |
|---|---|---|---|---|---|
| Own scans: create / view / export | ✔ | ✔ (own) | ✔ (own) | ✔ (own + all via admin) | ✔ |
| Other users' scans / projects / reports | ✗ 404 | ✗ 404 (unless assigned) | ✗ 404 | ✔ (admin views) | ✔ |
| Projects | own only | **assigned only** (unassigned → 404) | own only | all (admin console) | all |
| `GET /api/projects/{id}` | owner | assigned dev / owner | ✗ 404 | ✔ | ✔ |
| Project chat read/write | owner of project | assigned dev | ✗ 404 (not a participant) | ✔ (all) | ✔ |
| `GET /api/chat/unread` | own projects | assigned projects | ✗ (own none) | ✔ | ✔ |
| Human review: request | ✔ (own scan) | ✗ | ✗ | ✗ | ✗ |
| Human review: assign | ✗ | ✗ | ✗ | ✔ | ✔ |
| Review statuses: Fix Suggested / Verification in Progress / Resolved / Reopened | ✗ 403 | **assigned dev only** | ✗ | ✗ | ✗ |
| Review status: Fix Submitted | requester only | ✗ 403 | ✗ | ✗ | ✗ |
| Verdicts (verified / false positive) | ✗ 403 | **assigned dev only** | ✗ | ✗ 403 (deliberate) | ✗ (deliberate) |
| Findings triage (fix / ignore / false-positive marking on own scans) | ✔ own | ✔ (own) | ✗ | ✔ (admin) | ✔ |
| Tickets: create | ✔ | ✔ | ✔ | ✔ | ✔ |
| Tickets: respond / set status | ✗ 403 | ✗ 403 | ✔ | ✔ | ✔ |
| Tickets: creator reply / close | **creator only** (others 404) | creator only | creator only | creator only | creator only |
| AI provider config (BYOK) | own | own | own | own | own |
| AI review (consent + own key) | ✔ | ✔ | ✔ | ✔ | ✔ |
| AI support tickets queue | ✗ | ✔ (assigned devs) | ✔ | ✔ | ✔ |
| Admin console (`/admin`, `/api/admin/*`) | ✗ 403 | ✗ 403 | ✗ 403 | ✔ | ✔ |
| Admin: roles / platform / api-customers | ✗ | ✗ | ✗ | ✗ **403 (Super-Admin only, by design)** | ✔ |
| Role changes (PATCH user role) | ✗ | ✗ | ✗ 403 (probe-verified) | ✔ (cannot create a 2nd Super Admin) | ✔ |
| v1 customer API (`/api/v1/*`) | with own API key | with own API key | with own API key | with own API key | with own API key |

## Invariants verified this round
1. **No implicit cross-permissions:** Support gets **no** admin or developer abilities (probe: support → admin endpoints, role-write, respond → all 403/404).
2. **Developers are blocked from unassigned projects** (404, not 403 — existence hidden).
3. **Role changes are server-side only**; the browser role string is decorative.
4. **Exactly one Super Admin**; `bootstrap_configured` reflects the owner's Vercel env action.
5. **Chat participants** are strictly owner + assigned Developer + platform admins (support → 404).

## ⚠️ Unresolved nomenclature — flagged, not invented
The requirement mentions a “**PR**” permission for Support. No repository document defines this term (grep over all docs found no definition; the data-flow diagram models no such step for Support). It is recorded in [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) for clarification. **No permission was invented or granted for it.**
