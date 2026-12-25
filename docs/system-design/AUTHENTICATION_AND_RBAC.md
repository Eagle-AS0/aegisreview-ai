# Authentication & RBAC — AegisReview AI

## 1. Authentication and OAuth flow

```mermaid
sequenceDiagram
    participant U as Browser
    participant A as API (aegis/api/oauth.py)
    participant P as Identity provider (Google/GitHub/MS/Apple)

    U->>A: GET /api/auth/oauth/google
    A->>A: configured? (else honest 503, no fake button)
    A->>U: 302 authorize URL + state (signed JWT in HttpOnly SameSite cookie) + PKCE S256
    U->>P: user authenticates at provider
    alt user cancels or provider errors
        P-->>U: redirect ?error=…
        U->>A: GET callback?error=…
        A-->>U: 302 /app?oauth_error="…cancelled or denied" (cookie cleared)
    else success
        P-->>U: redirect callback?code&state
        U->>A: GET callback?code&state
        A->>A: compare cookie↔state (CSRF), decode + expiry, PKCE
        A->>P: token exchange (server-to-server TLS)
        A->>P: fetch identity (userinfo / verified emails / JWKS)
        A->>A: find_or_create_user: link by (provider, sub) or verified e-mail
        A->>A: issue single-use 60s exchange code
        A-->>U: 302 /app?otc=…
        U->>A: POST /api/auth/oauth/exchange {code}
        A-->>U: access+refresh tokens (normal session)
    end
```

**Guarantees** (all test-enforced in `tests/test_oauth.py`):

1. New OAuth accounts are always role **user**; profile claims can never
   grant staff roles.
2. An existing account is linked by verified provider e-mail — never
   duplicated. Unverified provider e-mails are refused outright (anti
   account-takeover).
3. `state` is a signed JWT bound to the provider, stored in an HttpOnly
   SameSite=Lax cookie; mismatch → rejected as possible CSRF.
4. The real tokens are issued only after the browser redeems the single-use
   code, so provider redirects can never directly mint a session.
5. Secrets live server-side only; the SPA renders OAuth buttons **only** for
   providers reported configured by `/api/auth/oauth/providers`.

**Supabase Auth:** Supabase remains the database/auth storage platform, but
sign-in flows run through the application's own OAuth layer (already
test-covered, works on Vercel serverless, and keeps role assignment
server-side). Migrating flows into Supabase Auth would add a second session
model without removing any server-side check — deliberately not done
(architecture rule §K). OAuth client setup guide: `docs/OAUTH_CONFIGURATION.md`.

Sessions: JWT access/refresh; remember-me chooses localStorage vs
sessionStorage; refresh failure ends the session (secure logout clears both
stores); password reset + e-mail verification activate when SMTP env is set,
and the UI says so plainly when it is not.

## 2. Roles

| Role | Dashboard | Responsibilities |
|---|---|---|
| **Super Admin** (exactly one) | `/superadmin` | ownership of the platform: roles, platform settings, API customers |
| **Admin** | `/app/admin` | day-to-day operations: users (update/suspend), project assignment, tickets, reports, audit logs, review routing |
| **Developer** | `/app/developer` | verify findings on **assigned** projects; run the fix-verification loop; chat with project owners |
| **Support** | `/app/support` | ticket queue, respond/forward/close, AI-configuration support with sanitized diagnostics; **no implicit admin/dev powers** |
| **User** | `/app/overview` | own projects/scans, review requests, chat with their assigned developer, tickets |

## 3. Permission matrix (capability × role)

Authorization is **server-side only** (`ROLE_PERMISSIONS` in `aegis/db.py`,
enforced by FastAPI dependencies). This exact matrix is asserted by HTTP in
`tests/test_rbac_matrix.py` — CI fails if code and matrix diverge.

| Capability | Super Admin | Admin | Developer | User | Support |
|---|---|---|---|---|---|
| Manage users (create/suspend/delete) | ✔ | update/suspend/delete | ✗ | ✗ | ✗ |
| Grant roles | ✔ (never a 2nd Super Admin) | non-staff roles via users.update | ✗ | ✗ | ✗ |
| Create projects | ✔ | ✔ | own | ✔ own | ✗ (by default) |
| View projects | all | all (admin console) | **assigned only** (404 otherwise) | own | ✗ 404 |
| Run security scans | ✔ | ✔ | ✔ (own/assigned) | ✔ own | own |
| Review findings (verdicts) | ✗ deliberate | ✗ deliberate | **assigned dev only** | ✗ | ✗ |
| Review fix-loop statuses | ✗ | routing (assign) | Fix Suggested / Verification / Resolved / Reopened | Fix Submitted only | ✗ |
| Developer-user chat | ✔ (all) | ✔ (all) | assigned conversations | own conversations | ✗ 404 |
| Application settings (platform) | ✔ | ✔ (`platform.settings.manage`) | ✗ | ✗ | ✗ |
| Support operations | ✔ | ✔ | AI-config tickets (assigned) | request support | ✔ scope |
| Raw AI key access | **nobody** | **nobody** | **nobody** | own key only (BYOK) | **nobody** |

⚠️ **"PR" for Support** is undefined in every repository document — flagged in
`docs/KNOWN_ISSUES.md`; no permission was invented or granted for it.

## 4. Enforcement points

1. **Route guards:** `SupportUser`, `admin_permission`, `require_permission(...)`
   dependencies resolve the role from the DB row, never from the browser.
2. **Ownership scoping:** every per-resource route re-checks
   ownership/assignment (`owned_scan`, `owned_project`, `review_service.may_view`,
   chat participants, job isolation) — returns 404 where existence should hide.
3. **State-machine guards:** review transitions (`REVIEW_TRANSITIONS`) and the
   ticket lifecycle reject illegal moves with 409 before any role check result
   can be exploited.
4. **Audit:** `log_action()` records actor, action, target and IP for role
   changes, assignments, suspensions, ticket responses, job submissions.
5. **Database-level:** service-credential-only access (RLS bypassed by
   construction — see DATABASE_DESIGN.md §3).
