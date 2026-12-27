# AUTHENTICATION AUDIT (2026-12-27)

## Architecture (single system — no duplication)
First-party: own `users` table, bcrypt, JWT access+refresh with session
epochs, RBAC from ROLE_PERMISSIONS server-side. Supabase Auth NOT used
(auth.users empty by design — documented decision, docs/GOOGLE_AUTH_SETUP.md
§1). Google = OIDC federation INTO the first-party system (GIS ID-token +
PKCE code-flow), never a second session realm.

## Admin login — current truth
- The "admin login breaks" incident is **PF-1**: prod's DATABASE_URL password
  is rejected → fallback SQLite has no real accounts → any real admin email
  401s. NOT a code defect: the same code verified admin-side flows in CI and
  the preview; bootstrap super-admin works wherever env bootstrap applies
  (health admin_exists/super_admin_exists come from the fallback bootstrap).
- Requirements re-verified in code+tests: role from DB (never browser),
  admin routes gated by admin_permission(...), admin.html rejects non-admin
  sessions, unauthorized → 403, logout revokes (epoch bump), sessions
  persist across refresh (me + refresh token tests).
- Owner recovery after PF-1 fix: log in with the real admin account from the
  koidvejsmviqocbkclgr DB (accounts untouched there).

## Google Sign-In (37 tests)
- New users: role=user, onboarding wizard; Developer selection → pending
  request (never auto-approved; verified tools 403 pre-approval); no OAuth
  claim can grant admin. Returning users: existing role/permissions
  preserved; identity linked by (provider, sub); verified-email-only
  auto-linking (takeover defense); disabled accounts blocked.
- Validation: RS256/JWKS, audience, issuer, expiry, server-issued nonce,
  email_verified. CSRF: signed state cookie + PKCE. Errors: cancelled →
  friendly redirect; no open redirects. Session: access+refresh identical to
  password login; logout + epoch revocation shared.
- PROD STATUS: BLOCKED (PF-3) — client ID not yet in Vercel env.

## Forgot password (23+ auth-flow tests + 4 transport tests)
- Anti-enumeration (uniform response), single-use SHA-256-hashed tokens
  (30 min, jti unique, newest wins), epoch bump on reset (all sessions die),
  audit log, weak passwords 422, replay 400, no token/password logging.
- Email: branded multipart (HTML button + plain twin), Resend HTTP or SMTP.
- PROD STATUS: BLOCKED (PF-4) — transport env missing. Admin console reset
  available meanwhile.

## Secrets
- No credentials in repo (hygiene tests). Incidents: PR-015 (workflow
  password — removed; rotation = owner env edit; bootstrap re-syncs from env,
  so API-side rotation would be reverted), shared OAuth secret (rotate in
  Google Cloud; GIS needs no secret at all).

---

## Addendum — PR #81 recovery audit detail (2026-12-27)

Detailed findings from the parallel recovery session, merged into this canonical document to avoid divergent duplicates (root-level copies removed).

## 1. Architecture reality check

The app does **not** use Supabase Auth sessions. Identity lives in
`public.users` (bcrypt passwords, roles, session epochs); the API issues
its own HS256 JWTs (`aegis/security.py`). Verified against production
Supabase `ikmopfgsmifnsycpbtfe`: `auth.users` count = **0**, while
`public.users` holds the real accounts. Any "Supabase Auth login" the user
attempted against that project would fail by construction — there is
nothing to log into. The fix therefore targets the app's own auth stack
(which is complete) and corrects the Supabase Auth config for hygiene.

## 2. What was broken (root causes)

| # | Area | Root cause | Fix | Status |
|---|---|---|---|---|
| A-1 | Admin login (prod) | PF-01: `DATABASE_URL` stale → ephemeral SQLite, no admin row | Env fix (BLOCKED-user) + loud 503 guard in code | PARTIAL (code done) |
| A-2 | Admin login (SPA) | `super_admin` missing from `ROLE_HOME`/`ROLE_NAV`; `renderAdmin` guard `role !== 'admin'` | Added super_admin home/nav/guards | ✅ VERIFIED (jsdom 7/7) |
| A-3 | Sessions | `SECRET_KEY` unset → per-instance ephemeral signing key on serverless | `/tmp` key-file fallback + startup warning; env still required | Code ✅ / env BLOCKED |
| A-4 | Forgot password | `email_ready()` required `PUBLIC_ORIGIN` → "not configured", no mail | Per-request origin derivation; readiness = SMTP configured | ✅ INTEGRATION VERIFIED (local SMTP capture) |
| A-5 | Registration verify link | Built from possibly-empty `PUBLIC_ORIGIN` | Same `_origin(request)` helper | ✅ |
| A-6 | Public health | Leaked DB host/project ref in fallback reason | Host scrubbed; `config_warnings` codes added | ✅ tested |

## 3. Google sign-in — what "implemented" actually means here

Both official flows are implemented server-side (`aegis/api/oauth.py`):

- **GIS (one-tap button):** browser loads `accounts.google.com/gsi/client`
  only when the server reports Google configured; server issues a 5-minute
  signed nonce JWT; the returned credential is validated against Google's
  JWKS (RS256 signature, `aud == GOOGLE_CLIENT_ID`, issuer, expiry,
  nonce match, `email_verified == true`) before any session is minted.
- **Authorization-code flow:** `GET /api/auth/oauth/google` → Google
  consent (PKCE S256 + signed state JWT + SameSite cookie) →
  `…/oauth/google/callback` → code exchange → identity fetch →
  `find_or_create_user` → single-use exchange code → normal app session.
- **Linking rules:** identity (`provider+sub`) first; email auto-link only
  when the provider verified the address; new accounts are always plain
  USER (developer = pending application; never admin via OAuth).
- **Tests:** 31 unit tests (`tests/test_oauth.py`) incl. forged-token
  rejection; garbage credential rejected live (401) during recovery repro.

**Not PRODUCTION VERIFIED** — requires user configuration:
`GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` in Vercel (Production/Preview),
Google Cloud console: Authorized JavaScript origin
`https://aegisreview-ai.vercel.app`, Authorized redirect URI
`https://aegisreview-ai.vercel.app/api/auth/oauth/google/callback`.
Do not reuse any previously exposed secret. Until then the UI honestly
renders no Google button (`/api/auth/oauth/providers` → `google: false`).

## 4. Forgot-password workflow (end-to-end, verified locally)

1. UI "Forgot password?" → `POST /api/auth/forgot` (uniform response, no
   account enumeration; throttled).
2. Server stores SHA-256 of a 30-minute `reset` JWT in
   `password_reset_tokens`; mails `…/app?reset=<token>` via SMTP.
3. SPA detects `?reset=`, shows new-password form (confirm + strength via
   existing validation), `POST /api/auth/reset` verifies signature, hash,
   expiry, single-use; bumps `session_epoch` (kills all old sessions).
4. Login with new password verified; reuse of the link rejected.

Local proof (2026-12-27): real SMTP capture → token → reset → old password
401, new password 200, reuse 400. Production verification pending SMTP env
(PF-03) + DATABASE_URL fix (PF-01).

## 5. Session handling

- Access 12h + refresh 14d JWTs; refresh rotates via `/api/auth/refresh`;
  `session_epoch` invalidates all tokens on password change/reset/
  logout-all. SPA persists per remember-me (localStorage vs sessionStorage)
  and auto-refreshes once on 401. Logout (client) clears storage;
  logout-all (server) bumps epoch.
- Login throttling per (IP,email) via ratelimit layer (Redis when present);
  dummy-bcrypt comparison keeps unknown-email timing uniform.

## 6. Role→surface matrix (server-enforced, DB-read per request)

| Role | SPA home | Admin console | Developer tools | Notes |
|---|---|---|---|---|
| super_admin | admin | ✅ (fixed) | ✅ | All permissions; self-review still denied |
| admin | admin | ✅ | ✅ | Developer approvals are Super-Admin-only |
| developer | developer | ❌ | ✅ gated by approval+permissions | Pending/suspended ⇒ reduced sets |
| support | support | ❌ | Ticket surfaces only | No platform admin |
| user | dashboard | ❌ | ❌ | Own data only |

## 7. Remaining BLOCKED (user action, exact)

1. Vercel `DATABASE_URL` → `ikmopfgsmifnsycpbtfe` pooler (PF-01).
2. Vercel `SECRET_KEY` (PF-02).
3. Vercel `SMTP_*` + `PUBLIC_ORIGIN` (PF-03).
4. Vercel `GOOGLE_CLIENT_ID/SECRET` + Google console origins (PF-06).
5. Decide the fate of the stale second Supabase project
   (`koidvejsmviqocbkclgr`) — if it holds real user data, migrate it or
   repoint deliberately; never leave two "production" databases.
