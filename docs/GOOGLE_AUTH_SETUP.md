# Google Sign-In Setup — AegisReview AI

**Status (2026-12-25):** implemented and merged — Google Identity Services
(FedCM) with the official rendered button, server-side ID-token validation,
and the app's own session system. **Production activation requires the owner
to create the Google OAuth client and set one environment variable** (§5) —
until then the button honestly does not appear.

---

## 1. Architecture decision — read this first (inspection outcome)

The brief asked to integrate Google sign-in through **Supabase Auth**. The
pre-implementation inspection (required by the brief itself) found:

- AegisReview has its **own complete authentication architecture**: own
  `users` table, bcrypt passwords, own JWT sessions (python-jose), session
  epochs, RBAC derived server-side from `users.role`, and a **real,
  tested OAuth authorization-code flow** (`aegis/api/oauth.py`) for Google /
  GitHub / Microsoft / Apple with PKCE, CSRF-signed state cookies,
  verified-e-mail account linking and single-use exchange codes.
- The app **does not use Supabase Auth at all** (`auth.users` is empty by
  design — see `docs/database/RLS_SECURITY.md`), and production currently
  runs on its own PostgreSQL (not the Supabase project).

Adding Supabase Auth sessions would therefore **create a second
authentication system** — which the brief's own §1 forbids ("Preserve the
existing authentication architecture… Do not create a second authentication
system") — and would duplicate profiles (`auth.users` vs `users`), bypass
the audited RBAC/session code, and silently change session semantics for
every existing user. **Decision: Google Identity Services ID-token flow,
validated server-side, integrated with the existing session/account/RBAC
system.** The mapping to the brief's "Option B":

| Brief (Supabase wording) | Actual implementation |
|---|---|
| Receive the Google credential | `google.accounts.id` callback → `POST /api/auth/google/gis` |
| Validate it through Supabase Auth | Full validation in `aegis/api/oauth.py::_validate_google_id_token` (Google JWKS signature, `aud`, issuer, expiry, nonce, verified e-mail) |
| Handle nonce validation correctly | Server-issued signed nonce (`GET /api/auth/google/gis-nonce`), 5-min TTL, compared constant-time |
| Establish a real session | The app's own access/refresh JWTs (same shape as password login) |
| Handle errors | Same safe-error discipline as the existing OAuth flow |

The optional Supabase-Auth path (if the product ever migrates) is documented
in §8 — nothing in this change blocks it.

## 2. What was implemented

**Backend (`aegis/api/oauth.py`):**
- `GET /api/auth/google/gis-nonce` — issues the signed, 5-minute nonce.
- `POST /api/auth/google/gis {credential, nonce}` — validates the ID token
  (RS256 signature against Google's cached JWKS, audience = our client id,
  issuer `accounts.google.com`, expiry, nonce match, `email_verified`,
  `sub` + e-mail presence) then resolves the account through the **same
  `find_or_create_user` rules as every other provider**: existing identity →
  sign in; verified-e-mail match → link the identity (never duplicate
  accounts); otherwise create a new account with **role `user`**. Returns
  `{access_token, refresh_token, user}` — identical to `POST /api/auth/login`.
- `GET /api/auth/oauth/providers` now also exposes the **public** `google_client_id`
  (client IDs are public by design; the client secret is never sent to the
  browser and stays server-side).

**Frontend (`aegis/static/index.html`, `js/api.js`, `js/app.js`):**
- Official Google button rendered by Google's own library
  (`google.accounts.id.renderButton` — branding handled by Google itself),
  loaded from `https://accounts.google.com/gsi/client`, initialized with
  `use_fedcm_for_prompt: true` (FedCM) and `auto_select` for returning users.
- States: loading (button dimmed), success (session + toast + dashboard),
  failure (server message shown), dismissed prompt (silent — that is a
  cancel, not an error), CDN blocked (button hidden; the redirect-based
  Google flow remains), double-submit guard.
- The redirect-based Google button is hidden whenever GIS is active — exactly
  one Google flow is offered (brief §3: do not mix flows). GitHub /
  Microsoft / Apple keep their existing redirect buttons.

**Role safety (unchanged, verified by tests):** Google profile data never
determines permissions; new Google accounts are `user`; Developer requires
Super-Admin approval of `developer_requests` exactly as before; existing
roles (including the single Super Admin) are never altered by sign-in.

**Scope & privacy:** authentication only — no Gmail/Drive/Calendar scopes,
no refresh tokens from Google are stored (GIS issues an ID token, not an
access token), only `sub` / e-mail / verified / name / picture-equivalent
claims are read, and the identity is stored as `user_identities (google, sub)`.

## 3. Google Cloud configuration (owner, ~10 minutes)

1. **Create/select a project** at https://console.cloud.google.com
   (e.g. "AegisReview").
2. **Google Auth Platform** (console → "Google Auth Platform"): create the
   **OAuth consent screen** — External, app name "AegisReview AI", support
   e-mail = yours, developer contact = yours. Scopes: the defaults
   (`openid`, `…/auth/userinfo.email`, `…/auth/userinfo.profile`) are enough —
   do **not** add restricted/sensitive scopes.
3. **Clients → Create client → Web application:**
   - **Authorized JavaScript origins** (required by GIS/FedCM):
     - `https://aegisreview-ai.vercel.app`
     - `http://127.0.0.1:8000` and `http://localhost:8000` (local development)
     - add your Vercel preview domain(s) if you want Google sign-in there
   - **Authorized redirect URIs** (only needed for the legacy redirect flow
     that stays available to the other providers; harmless to add):
     - `https://aegisreview-ai.vercel.app/api/auth/oauth/google/callback`
     - `http://127.0.0.1:8000/api/auth/oauth/google/callback`
   - Never invent callback URLs — the redirect URI above is exactly what the
     app computes (`{origin}/api/auth/oauth/google/callback`).
4. Copy the **Client ID** (`….apps.googleusercontent.com`) and the **Client
   Secret** (secret only if you also enable the redirect flow).
5. Publishing status: "Testing" works for accounts you list as test users;
   "In production" once you're ready for any Google account.

## 4. Supabase configuration

Nothing is required in Supabase for this feature: the app's sessions, users,
identities and RBAC live in the application database, and the Google provider
is handled entirely by AegisReview's backend + GIS. (Supabase Auth's Google
provider, Site URL and redirect allow-lists in
`Authentication → URL Configuration` matter only if/when §8's migration is
chosen. The Supabase callback URL pattern for reference:
`https://ikmopfgsmifnsycpbtfe.supabase.co/auth/v1/callback` — used only by
that path, never by this integration.)

## 5. Vercel environment variables (owner, 1 minute)

| Variable | Required | Purpose | Placeholder |
|---|---|---|---|
| `GOOGLE_CLIENT_ID` | **Yes** (GIS) | Validates GIS ID tokens (audience) + enables the button | `YOUR_GOOGLE_CLIENT_ID.apps.googleusercontent.com` |
| `GOOGLE_CLIENT_SECRET` | Only for the redirect flow | Server-side code exchange for the other providers' flow | `YOUR_GOOGLE_CLIENT_SECRET` |

Set both in **Vercel → Settings → Environment Variables → Production**
(and Preview if wanted) — values never go into the repository. You can set
them by hand, or via the operator workflow
(`gh workflow run fix-vercel-deployment.yml -f google_client_id=… -f google_client_secret=…`),
which upserts them into the project. Then redeploy — the button appears only
when the server reports Google configured.

## 6. Local development

Zero extra setup: the app falls back to SQLite and the button appears as soon
as `GOOGLE_CLIENT_ID` is in your `.env` (copy from `.env.example`). Use
`http://127.0.0.1:8000` in the authorized origins (port must match).

## 7. Testing & troubleshooting

**Already automated (453+ suite):** nonce issuance/expiry, signature/audience/
issuer/expiry/verified-e-mail rejection, nonce mismatch & foreign nonce,
new-user role safety, returning-user idempotence, verified-e-mail linking
without duplication, developer-role preservation, unconfigured → honest 401,
providers payload exposes the public client id and never the secret. UI
harnesses (jsdom, 23/23) pass with the GIS branch present.

**Real-Google checklist (owner, after setting the env vars — do not mark
done until executed):** new Google account registration → onboarding wizard;
existing e-mail account links (same e-mail, role preserved); account chooser
on sign-in; cancelled chooser (silent, still on login page); wrong-password
accounts unaffected (password login untouched); logout only ends the app
session (Google account stays signed in — by design); refresh after login;
mobile Chrome + desktop Chrome/Firefox/Safari; FedCM prompt appears for
returning users only with prior consent.

| Symptom | Cause | Fix |
|---|---|---|
| Button doesn't appear | `GOOGLE_CLIENT_ID` unset in that environment | set + redeploy; check `/api/auth/oauth/providers` |
| `origin_mismatch` in console | origin not registered in Google Cloud | add the exact origin (scheme+host+port) |
| `idpiframe/ FedCM` errors in Safari < 16.4 | FedCM unsupported | Google library falls back internally; else the redirect flow covers it |
| "This sign-in attempt expired" | nonce older than 5 min (e.g. slept tab) | click again — a fresh nonce is fetched per attempt |
| 401 "not configured" | client id missing server-side | env var + redeploy |

## 8. Optional future path: Supabase Auth (documented, not implemented)

If the product ever standardizes on Supabase Auth: enable the Google provider
in `Authentication → Providers` with the same client id + secret and
Supabase's callback URL, add the Supabase redirect URL to the allow-list,
and migrate session checks to Supabase JWTs — **and** link `auth.users` to
the existing `users` table via `user_identities` to preserve roles and
accounts. That is a deliberate migration (runbook-style, with the §18 safety
rules), not a drop-in swap, and is intentionally out of scope here.
