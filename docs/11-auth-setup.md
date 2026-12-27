# Authentication setup — password, social login, e-mail flows

AegisReview supports several sign-in methods behind one account system. This
document lists what works out of the box, what needs credentials, and exactly
where to put them.

## Supported login methods

| Method | Status without configuration | After configuration |
| --- | --- | --- |
| Email + password (User / Developer / Support / Admin) | works | works |
| Registration with role choice (User, Developer, Support — never Admin) | works | works |
| **Google** sign-in | button shown, honestly disabled | full sign-in |
| **GitHub** sign-in | button shown, honestly disabled | full sign-in |
| **Microsoft** (Entra ID / personal MS account) sign-in | button shown, honestly disabled | full sign-in |
| **Apple** sign-in | button shown, honestly disabled | full sign-in |
| Forgot password → reset link by e-mail | honest “ask your workspace admin” note | real reset link |
| E-mail verification on registration | off by default (no behaviour change) | opt-in via env |

The UI never shows a fake success: buttons for providers without credentials
are disabled with a visible hint, the API answers `503 … not configured`, and
“forgot password” tells the truth depending on whether SMTP is set up.

## Architecture (why not Supabase Auth?)

Authentication is **first-party FastAPI auth** that has shipped with the app
since the beginning:

* passwords hashed with **bcrypt**, sessions as **JWT (HS256)** — 12 h access
  tokens + 14-day refresh tokens, stored in `localStorage` (`aegis.tokens`);
* roles (`user`, `developer`, `support`, `admin`) enforced **server-side** on
  every protected endpoint — the client never assigns authority;
* Supabase in this project is the **data layer only** (PostgreSQL). Supabase
  Auth (GoTrue) was never wired up, so there is no second identity store to
  migrate from. OAuth and e-mail flows were added into the existing auth
  stack so there is exactly **one user table and one session format** —
  existing accounts, roles, and dashboards are untouched.

If you ever want to move to Supabase Auth instead, the alternative is to
enable GoTrue in the Supabase project (`ikmopfgsmifnsycpbtfe`), configure its
providers in the Supabase dashboard, and replace `aegis/api/app.py` auth
endpoints with Supabase session verification — that is a migration, not a
configuration step, and it is deliberately **not** required here.

## OAuth security model

* Authorization-code flow, **server-side only** — client secrets live in
  server environment variables and are never sent to the browser.
* `state` = short-lived signed JWT in an `HttpOnly`, `SameSite=Lax` cookie,
  compared against the value the provider returns (CSRF protection).
* **PKCE (S256)** for Google, Microsoft, Apple; GitHub uses plain code flow.
* Identity resolved from the provider itself (userinfo endpoints, GitHub’s
  verified e-mail list, Apple `id_token` validated against Apple’s JWKS).
* After the callback the browser gets a **single-use, 60-second code**
  (`/app?otc=…`) which `POST /api/auth/oauth/exchange` redeems for a normal
  session — no tokens ever travel in the URL.
* **Duplicate prevention:** `(provider, provider_sub)` is unique in
  `user_identities`. A social account maps to exactly one local user. If the
  verified e-mail already belongs to an account, the provider identity is
  **linked to that account** (no second row) and the existing password keeps
  working.
* **Roles:** every *new* social account is created with the default `user`
  role. Existing accounts keep their role when linking. Admin is only ever
  granted by an existing admin through Admin console → Users & roles —
  never selectable anywhere in the UI.

## Environment variables

Set these on the server (locally in `.env`, in production in **Vercel →
Project → Settings → Environment Variables**). Empty = provider reports
“not configured”.

| Variable | Purpose |
| --- | --- |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google OAuth client |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | GitHub OAuth app |
| `MICROSOFT_CLIENT_ID` / `MICROSOFT_CLIENT_SECRET` | Entra ID / Microsoft app |
| `APPLE_CLIENT_ID` | Apple Services ID (web) or bundle id |
| `APPLE_CLIENT_SECRET` | pre-generated Apple client secret, **or** use the three below |
| `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY` | generate Apple’s 7-day secret from a `.p8` key automatically |
| `SMTP_HOST`, `SMTP_PORT` (default 587) | outgoing mail server |
| `SMTP_USER`, `SMTP_PASSWORD` | SMTP credentials (if required) |
| `SMTP_FROM` | From address (also required to enable mail flows) |
| `PUBLIC_ORIGIN` | absolute site origin used inside emails — `https://aegisreview-ai.vercel.app` (prod) or `http://127.0.0.1:8124` (local) |
| `REQUIRE_EMAIL_VERIFICATION` | `true` = new e-mail registrations must verify before signing in (default `false`) |

Mail-based flows (reset, verification) activate only when **all** of
`SMTP_HOST`, `SMTP_FROM`, and `PUBLIC_ORIGIN` are set. Until then they answer
with the honest “not configured / ask your workspace admin” message.

## Redirect URIs (exact values to register with each provider)

Local development → `http://127.0.0.1:8124/api/auth/oauth/{provider}/callback`
Production → `https://aegisreview-ai.vercel.app/api/auth/oauth/{provider}/callback`

Register **both** (providers allow multiple URIs). `{provider}` is one of
`google`, `github`, `microsoft`, `apple`.

### Google
1. <https://console.cloud.google.com/apis/credentials> → Create OAuth client ID → **Web application**.
2. Authorised redirect URIs: the two URIs above (`…/google/callback`).
3. Copy Client ID + Client secret → `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`.
4. (Optional) publish the OAuth consent screen so non-test users can sign in.

### GitHub
1. <https://github.com/settings/applications/new> → New OAuth App.
2. Homepage URL: `https://aegisreview-ai.vercel.app`; callback: the two
   `…/github/callback` URIs.
3. Copy Client ID + Client secret → `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`.

### Microsoft
1. <https://portal.azure.com> → App registrations → New registration.
2. Supported account types: “Accounts in any organizational directory and
   personal Microsoft accounts” (covers Entra + MSA).
3. Redirect URI type **Web**: the two `…/microsoft/callback` URIs.
4. Certificates & secrets → New client secret → `MICROSOFT_CLIENT_ID`,
   `MICROSOFT_CLIENT_SECRET`.

### Apple
1. <https://developer.apple.com/account> → Certificates, Identifiers &
   Profiles → **Identifiers → Services IDs** → new (e.g.
   `com.example.aegisreview.web`) → enable “Sign in with Apple”.
2. Configure the two `…/apple/callback` URIs and the same return URL.
3. Create a **Sign in with Apple key** (.p8) → note Key ID + Team ID.
4. Either generate a client secret yourself and set `APPLE_CLIENT_SECRET`,
   or set `APPLE_TEAM_ID`, `APPLE_KEY_ID`, and `APPLE_PRIVATE_KEY` (PEM
   content; `\n` newlines are accepted) and the server generates the 7-day
   secret itself.
   `APPLE_CLIENT_ID` = the Services ID from step 1.

## E-mail (SMTP) setup

Any transactional SMTP service works (e.g. Postmark, SendGrid, Mailgun,
Amazon SES, or your provider’s SMTP). Example:

```
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USER=aegis@example.com
SMTP_PASSWORD=••••••••
SMTP_FROM=AegisReview <no-reply@example.com>
PUBLIC_ORIGIN=https://aegisreview-ai.vercel.app
```

With this set:

* **Forgot password** emails a link → `/app?reset=<token>` → “Set a new
  password” screen; token valid 30 minutes, single password change.
* **Registration** (when `REQUIRE_EMAIL_VERIFICATION=true`) emails
  `/app?verify=<token>` (24 h); unverified users are rejected at login with
  a clear message and a “Resend verification email” action.

Without it, both flows answer honestly instead of pretending mail was sent.

## Supabase notes

* The database itself needs no auth configuration — AegisReview’s schema
  (users, identities, codes) is created automatically by
  `Base.metadata.create_all` + additive migrations on boot.
* New tables added by this feature: `user_identities`, `oauth_codes`, plus
  the `users.email_verified` column (added idempotently to existing DBs).
* If you complete the Supabase reconfigure to project `ikmopfgsmifnsycpbtfe`,
  no auth-specific steps are required there — only the standard connection
  strings (`DATABASE_URL`) already documented in README.

## Authentication testing results (executed locally, this change)

| Suite | Result |
| --- | --- |
| `python3 -m pytest -q` | **209 passed** (189 pre-existing + 20 new OAuth/e-mail tests) |
| `deploy/e2e.py` | **72 / 72 passed** |
| `deploy/ui_check.py` | **6 / 6 passed, 0 console errors** |
| `deploy/role_smoke.py` | **20 / 20 passed** |
| multi-auth UI script (social row, honest disabled state, forgot, reset, verify, OAuth error handoff, failed exchange, demo login regression) | **all green**, 0 real console errors |

New backend tests cover: provider discovery, honest 503 for unconfigured
start, CSRF/state cookie enforcement, callback → find-or-create →
single-use exchange, duplicate-account prevention (link-by-email keeps the
password login working), role always `user` for new social sign-ups,
disabled-account blocking, forgot/reset end-to-end with a stubbed mailer,
verification gate + completion, resend honesty, and regression of the
original login/register/role endpoints.

**Not testable without real credentials:** the live round-trips to
Google/GitHub/Microsoft/Apple themselves. Once the env vars above are set,
verify one sign-in per provider on staging first; the callback failures (if
any) surface as a clear message on the sign-in screen — check
`/api/auth/oauth/providers` returns `true` for the provider first.

## Quick verification checklist

1. `curl /api/auth/oauth/providers` → `true` for each configured provider.
2. Sign-in page: configured buttons are enabled, unconfigured ones are
   disabled with the hint.
3. Complete one real sign-in per provider → lands in the dashboard with
   role `user`.
4. Sign out → password login with the same email still works (linked, not
   replaced).
5. Forgot password (SMTP set) → link works once, old password rejected
   afterwards.
6. Admin console still grants/changes roles — social users stay `user`
   until an admin changes them.

## Production recovery checklist (2026-12-27)

If production auth misbehaves (admin can't log in, reset mail never
arrives, Google button missing), check these Vercel env vars first —
`GET /api/health` → `config_warnings` names the missing ones
(`database_fallback`, `secret_key_unset`, `smtp_unconfigured`,
`public_origin_unset`). All are **business-configuration**, not code:

| Variable | Required value | Why |
|---|---|---|
| `DATABASE_URL` | `postgresql://postgres.ikmopfgsmifnsycpbtfe:<DB_PASSWORD>@aws-1-eu-west-1.pooler.supabase.com:6543/postgres?sslmode=require` | Canonical Supabase project. A stale project ref here = silent SQLite fallback (auth returns 503 by design). Reset the DB password in Supabase → Settings → Database if unknown. Remove/replace any stale `POSTGRES_URL`. |
| `SECRET_KEY` | `python -c "import secrets;print(secrets.token_urlsafe(48))"` | Stable JWT signing across serverless instances. |
| `PUBLIC_ORIGIN` | `https://aegisreview-ai.vercel.app` | Canonical origin in reset/verify mail links. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Your mail provider (e.g. Resend `smtp.resend.com:587`, user `resend`, `SMTP_FROM=no-reply@yourdomain`) | Password-reset + verification mail. Supabase's built-in mailer does **not** send app mail. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Newly rotated OAuth Web client (never reuse an exposed secret) | Enables Google buttons (GIS + code flow). |
| Google console | Authorized JavaScript origin: `https://aegisreview-ai.vercel.app`; Authorized redirect URI: `https://aegisreview-ai.vercel.app/api/auth/oauth/google/callback` | GIS + redirect flow origins. |
| `SUPER_ADMIN_EMAIL` + `SUPER_ADMIN_PASSWORD` | Owner only; remove after bootstrap if desired | Guaranteed owner recovery account (creates/promotes, never downgrades). |

Supabase project Auth settings (already corrected 2026-12-27): Site URL
`https://aegisreview-ai.vercel.app`, redirect allowlist includes the
production origin. Note the app's sessions are its own JWTs — Supabase
Auth (GoTrue) is not the identity store (`auth.users` is intentionally
unused); Google sign-in talks to Google directly.
