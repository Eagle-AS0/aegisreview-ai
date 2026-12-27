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
