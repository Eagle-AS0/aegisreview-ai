# Legal Documents Implementation — Terms of Service & Privacy Policy

Status: **IMPLEMENTED + LOCALLY VERIFIED** (server contract, public pages, consent
storage, and renewal path verified against a local server; production verification
pending deploy — see §8).

## 1. Public legal pages

| Route | File | Notes |
|---|---|---|
| `GET /terms` | `aegis/static/terms.html` | 17 sections, TOC anchor nav, served **without authentication** |
| `GET /privacy` | `aegis/static/privacy.html` | 17 sections, TOC anchor nav, served **without authentication** |

- Both are rendered by static routes registered in the SEO route factory in
  `aegis/api/app.py` (before the `/robots.txt` catch-all; `/app` and other SPA
  routes keep working — direct URL and refresh verified locally).
- `aegis/static/css/legal.css` provides the responsive layout (existing design
  system tokens, no gradients/emojis/AI-generic layout).
- Each page stamps **`Version 1.0 · Last updated 2026-12-27`** in its header and
  footer, with a back-to-login link and semantic `h1 → h2` hierarchy.
- **Content honesty:** the documents describe the actual implementation (Fernet-
  encrypted BYOK keys, bcrypt password hashing, hashed single-use email tokens,
  scan payloads discarded after analysis, AI calls only through the user's own
  provider key, localStorage/sessionStorage usage, third-party AI providers
  processing under their own policies). The following claims are **explicitly
  marked placeholders** and MUST be replaced by the owner / legal review before
  being treated as final:
  - `[legal entity name — owner to provide]`
  - `[contact email — owner to provide]`
  - `[retention period — owner to provide]`
  - `[SLA — owner]`
  - `[GDPR/CCPA process — owner/legal review]`
- No compliance certifications, addresses, or retention periods are claimed.

## 2. Auth-card integration (login + signup)

`aegis/static/index.html`:

- Footer under the auth card, visible in both login and signup modes (desktop +
  mobile): *"By continuing, you agree to our [Terms of Service] and [Privacy
  Policy]."* — both names are clickable links to `/terms` / `/privacy`.
- Signup-only field `#terms-field` with an **initially unchecked** checkbox:
  *"I have read and agree to the Terms of Service and Privacy Policy."* — both
  document names clickable. `app.js` `showAuth()` toggles it with the other
  signup-only fields.

## 3. Consent enforcement (server-side)

- `aegis/api/schemas.py` — `RegisterIn.accept_terms: bool = False`.
- `aegis/api/app.py` register endpoint rejects `accept_terms != True` with
  **422** and the message *"You must accept the Terms of Service and Privacy
  Policy to create an account."* The client checkbox is UX, never the gate.
- On success the server records the consent row itself (the client cannot
  supply versions or method). Audit log action: `legal.consent_recorded`.
- Frontend: `app.js` blocks signup submit until `#auth-terms` is checked and
  passes the flag through `AegisAPI.register(..., accept_terms)`; a 422 renders
  in the auth error box.

## 4. Consent storage (Supabase / Postgres)

- Model `LegalConsent` in `aegis/db.py` → table **`consent_records`**
  (`id` varchar(32) PK, `user_id` FK → `users.id` ON DELETE CASCADE,
  `terms_version`, `privacy_version`, `consent_method`,
  `accepted_at` timestamptz). Indexes on `user_id` and `accepted_at`.
- **Append-only by design:** every acceptance inserts a new row; rows are never
  updated or deleted by application code → version history is preserved.
- `consent_method` values: `signup` (password registration), `oauth_onboarding`
  (recorded by the onboarding-wizard consent gate, §17 — OAuth newcomers are
  never silently accepted), `renewal` (authenticated POST after a material
  update; also used when an OAuth user re-accepts via `POST /api/auth/consent`).
- **No PII beyond the FK** — no emails, names, IPs, or passwords in the table.
- Migration: `supabase/migrations/20261227120000_legal_consent_records.sql`
  (create-if-not-exists + indexes + RLS enable + policies: select-own via
  `request.jwt.claims`, deny REST insert/update/delete; the application server
  writes with its own role after authentication).
- The app's `create_all` cold-start path creates the table automatically on any
  database; the migration additionally supplies the RLS policies for the
  Supabase REST surface. **Owner action:** apply the migration on the production
  Supabase project (Supabase connector was 403 for this session — see §8).

## 5. Consent status + renewal API

- `GET /api/auth/consent` (authenticated) →
  `{terms_version, privacy_version, last_updated, accepted, accepted_at,
  accepted_terms_version}`. `accepted` is true iff a row with the **current**
  versions exists (version-match, not latest-row ordering — same-second
  timestamps are not orderable on SQLite).
- `POST /api/auth/consent` (authenticated) → records a new row with
  `consent_method = "renewal"` if any prior row exists, else
  `"oauth_onboarding"`.
- **Existing users are never blocked from login** — pre-feature accounts (no
  rows) log in normally; they see a non-blocking renewal prompt after sign-in.

## 6. OAuth handling

- Google Identity Services (GIS) accounts: created **without** consent (there
  is no signup checkbox in that flow); the §17 onboarding wizard's final step
  (`doneStep()` in `app.js`) checks `GET /api/auth/consent` and, when
  `accepted === false`, shows an explicit, unchecked consent step with a
  disabled *Agree & continue* button; acceptance is recorded server-side as
  `oauth_onboarding`. Skipping is impossible (step is mandatory), silent
  acceptance is impossible (checkbox starts unchecked).
- Any signed-in user with outdated consent sees a one-time **non-blocking**
  renewal modal after sign-in (`maybeLegalRenewalPrompt()` in `app.js`):
  unchecked checkbox → *Agree & continue* (POST `renewal`) or *Not now*.

## 7. Tests

- New: `tests/test_legal_consent.py` (6 tests: public pages + version stamps +
  placeholders, auth-card links, 422 without consent, 201 + persisted row with
  correct versions/method, status + renewal round-trip, legacy login) and
  `tests/test_oauth.py::test_gis_user_without_consent_is_flagged_by_status`.
- All 24 previous register call sites in the suite updated to send
  `accept_terms: true` (enforcement exercised by the dedicated tests).
- **Full suite: 527 passed** (`pytest -q`, 3m02s). `ruff check` clean;
  `node --check` clean on both edited JS files.
- Live local verification (uvicorn :8124): `/terms` + `/privacy` → 200 public;
  register without consent → 422 (exact message); with consent → 201;
  `GET /api/auth/consent` → `accepted:true`, versions 1.0; `POST` →
  `consent_method:"renewal"`; unauthenticated consent → 401;
  `/static/css/legal.css` → 200; `/app` HTML contains both links, the footer
  line, and `#auth-terms`.

## 8. Limitations & pending production verification

- **Placeholders above must be filled before treating the documents as final**
  (legal-review flag, per brief).
- The RLS migration has **not** been applied to the production Supabase project
  (connector 403 for this session; no direct DB access). The application's
  `create_all` will create the table itself on next cold start, but RLS
  policies for the Supabase REST surface require the owner to run the
  migration in the Supabase SQL editor.
- Production deploy + public-page verification (`https://aegisreview-ai.vercel
  .app/terms`, `/privacy`) to be confirmed after merge; prod still carries
  PF-1 (sqlite fallback until the owner fixes `DATABASE_URL`), which does not
  affect the static legal pages or the auth-card links.
- Consent reminder for Google/Microsoft/Apple native OAuth buttons (non-GIS
  providers are not configured on this deployment); if they are enabled later,
  they inherit the same onboarding gate automatically.

## Review corrections (2026-12-27)

The Terms TOC previously rendered raw Python tuple reprs (section titles plus
full section HTML), duplicating all Terms content in the DOM; bracketed
placeholders shipped in both documents; and several security claims were
incomplete against the implementation (flagged-code-line retention in
findings, report-record vs. file storage, provider list, rule-count claim).
All corrected — see `docs/LEGAL_REVIEW_REPORT.md` for the claim-by-claim
audit and `docs/LEGAL_OWNER_CHECKLIST.md` for remaining owner/legal items.
Regression coverage: `tests/test_legal_pages.py`.
