# OAuth Configuration Guide (Google / GitHub / Microsoft / Apple)

**Status: flow IMPLEMENTED AND TESTED (`tests/test_oauth.py`, 14 checks);
live provider E2E BLOCKED in the dev sandbox** — creating real OAuth client
apps requires owner access to the Google Cloud / GitHub / Azure / Apple
consoles. Follow this guide; the callback flow is already exercised end-to-end
by tests with mocked provider seams.

## 1. What is implemented (server-side, already tested)

* Authorization-code flow with signed `state` (HttpOnly SameSite=Lax cookie),
  PKCE S256 where supported, single-use 60 s exchange code before a session
  is minted.
* Account linking by `(provider, provider_sub)` or **verified** e-mail —
  duplicates prevented; unverified provider e-mails refused (anti-takeover).
* New OAuth accounts are always role **user**; profile claims can never
  elevate. Server-side-only role changes remain the only path.
* Cancelled authorization, incomplete/invalid callbacks, expired state →
  friendly `/app?oauth_error=…` redirect, cookie cleared, no session.
* UI: buttons render **only** for providers reported configured by
  `GET /api/auth/oauth/providers` — never a dead button.

## 2. Environment variables (never committed)

| Provider | Variables | Callback URL to register |
|---|---|---|
| Google | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | `https://YOUR-DOMAIN/api/auth/oauth/google/callback` |
| GitHub | `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | `https://YOUR-DOMAIN/api/auth/oauth/github/callback` |
| Microsoft | `MICROSOFT_CLIENT_ID`, `MICROSOFT_CLIENT_SECRET` | `https://YOUR-DOMAIN/api/auth/oauth/microsoft/callback` |
| Apple | `APPLE_CLIENT_ID` + (pre-generated `APPLE_CLIENT_SECRET` **or** `APPLE_TEAM_ID` + `APPLE_KEY_ID` + `APPLE_PRIVATE_KEY`) | Services ID return URL `…/api/auth/oauth/apple/callback` (form_post) |

For local development use the equivalent http://localhost:8000 callback.

## 3. Owner runbook — Google (example)

1. Google Cloud Console → APIs & Services → Credentials → **Create OAuth client ID** (Web application).
2. Authorized redirect URI: exactly `https://YOUR-DOMAIN/api/auth/oauth/google/callback`.
3. Copy client id/secret into Vercel → Settings → Environment Variables (Production + Preview) as `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`.
4. Redeploy (env changes need a new deployment) → open `/login`:
   **Continue with Google** now renders.
5. Verify: sign in with a fresh Google account → lands on the dashboard with role `user`; sign in with the e-mail of an existing password account → the **same** account (check `/api/admin/users` — no new row).

GitHub: Developer settings → OAuth Apps (same callback shape).
Microsoft: Entra ID → App registration → Web redirect URI (tenant `common` works).
Apple: developer.apple.com → Identifiers → Services ID; a `client_secret` JWT
is auto-generated from the `.p8` key when `APPLE_TEAM_ID`/`APPLE_KEY_ID`/
`APPLE_PRIVATE_KEY` are set.

## 4. Verification checklist (what "working" means)

- [ ] `/api/auth/oauth/providers` shows `true` for the configured provider.
- [ ] Sign-in completes and `/api/auth/me` shows role `user` for a brand-new identity.
- [ ] Same verified e-mail as an existing account links (no duplicate row).
- [ ] Cancelling at the provider returns to `/login` with a clear message and no session.
- [ ] Wrong/expired `state` → "Sign-in session mismatch/expired", no session.
- [ ] Role of a linked staff account is unchanged by OAuth sign-in.
