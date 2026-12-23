# 12 — Redesign, authentication flow & operations

This document records the complete product redesign pass: what the audit
found, what changed, how authentication now behaves end-to-end, and which
external configuration is still required in production.

## Audit summary (starting state)

The repository was a working FastAPI + vanilla-JS application with a strong
deterministic scanning engine and server-side RBAC (224 backend tests
passing). The problems were concentrated in presentation and a few
operational defaults:

| # | Finding | Severity |
|---|---|---|
| 1 | Login screen listed demo accounts with a shared, published password (`SEED_DEMO` defaulted to `true`, seeding a known-credential **admin** on every fresh production boot) | High |
| 2 | Login screen carried a "security posture" panel, connection pill and disabled OAuth buttons with hint text — clutter that undermined trust | Medium |
| 3 | No remember-me choice: all sessions persisted in `localStorage` indefinitely | Medium |
| 4 | Registration had no confirm-password or terms-acceptance validation in the UI | Low |
| 5 | No PDF report format (HTML/Markdown/JSON/SARIF only) although the dashboard promised PDF-class deliverables | Medium |
| 6 | Landing page was a generic template (grid/orb decorations, word-mask hero, JS accordion) with a favicon/OG image unrelated to the brand logo | Medium |
| 7 | `.env.example` omitted the OAuth and SMTP variables the code actually reads | Low |
| 8 | `CORS_ORIGINS=*` default with credentials disabled (acceptable for a bearer-token API, documented here for awareness) | Info |

The scanning engine, database schema, RBAC enforcement, ZIP/repo safety
guards and report pipeline were sound and were preserved unchanged.

## Authentication flow

```
Register ──► POST /api/auth/register ──► 201 TokenOut (access + refresh + user)
             └─ duplicate email → 409 · role must be user|developer|support
                (schema rejects "admin" with 422) · first user on an empty
                DB automatically becomes admin

Login ─────► POST /api/auth/login ──► 401 "Incorrect email or password"
             (generic, no user enumeration) · 403 if the account is disabled
             or e-mail verification is required and pending

Session ───► access token 12h (ACCESS_TOKEN_MINUTES), refresh token 14d
             (REFRESH_TOKEN_DAYS), HS256 JWT, bcrypt password hashing.
             Remember-me off → tokens live in sessionStorage only;
             on → localStorage. Refresh failure clears both and returns
             the user to a clean /app sign-in (no redirect loops).

Forgot ────► POST /api/auth/forgot → honest answer: a real reset e-mail
             when SMTP is configured, otherwise an explicit
             "email service not configured" message (never a fake "sent").
Reset ─────► POST /api/auth/reset with the single-use token from the e-mail
             link (?reset=… lands on the app's reset form).

OAuth ─────► Google/GitHub/Microsoft/Apple authorization-code flow.
             Buttons render only for providers configured server-side;
             unconfigured providers are hidden, not disabled-decorated.
```

Protected routes are enforced twice: the SPA guards views by role
(cross-role URLs fall back to the role home), and **every API endpoint
re-checks the role from the database** — guessing a URL returns 403/404
server-side. Project/scan access is ownership-checked (`owned_project`,
`accessible_scan`), so one user cannot read another's projects.

### Roles

| Role | Home | Can |
|---|---|---|
| Admin | `/app/admin` | everything, user management, role changes, audit logs, all reports/tickets |
| User | `/app/overview` | own projects, uploads, scans, findings, reports (HTML/MD/JSON/SARIF/PDF), tickets |
| Developer | `/app/developer` | assigned projects and their findings/remediation, triage |
| Support | `/app/support` | ticket queue, responses, status updates, notifications |

## Frontend design system

- **Tokens** (`aegis/static/css/tokens.css`): near-black graphite surfaces,
  hairline borders, indigo action accent (`#6366f1`), cyan/violet reserved
  for decoration, semantic severity colours only for findings. Dark is
  default; a light theme mirrors the same tokens.
- **Brand**: the supplied logo ships as transparent assets in
  `aegis/static/img/` (`logo-mark.png`, `logo-full.png`, favicons,
  apple-touch-icon) — used in the landing nav/footer, the sign-in card,
  the boot splash, the dashboard sidebar, and as favicon/OG images.
- **Landing** (`landing.html` + `landing.css` + `landing.js`):
  full-screen intro line → WebGL shader-ribbon hero (three sine ribbons,
  indigo/violet/cyan, additive, vignette + downward veil; Canvas-2D
  fallback) with character-by-character headline (42 ms steps) → band
  headers (mono eyebrow + section number + divider, two-column collapsing
  at 820 px) → four-track engine grid (independent canvas per tile) →
  spectrum field (72 bars, selected band solid indigo inside a stroked
  marker, live Hz readout, mono caption, paused off-screen) → workflow →
  statistics (53 rules · 22 languages · 43 CWEs · 5 export formats — all
  counted from the shipped engine registry) → native
  `<details>/<summary>` FAQ → centred closing + minimal mono footer.
  Content max-width 1152 px, gutter `clamp(20px, 5vw, 64px)`, grids
  4 → 2 (1000 px) → 1 (560 px). Scroll reveals: 20 px rise, 0.9 s,
  threshold 0.16, once. `prefers-reduced-motion` removes the intro,
  shader animation and reveals, showing content immediately.
- **Dashboard**: unchanged view structure and APIs; restyled panels,
  buttons, inputs, rail and score/states components on the new tokens,
  plus the clean auth card described above.

## PDF reports

`POST /api/scans/{id}/reports {"format":"pdf"}`,
`GET /api/scans/{id}/export?fmt=pdf` and report re-download all emit a
real PDF (`aegis/engine/exporters.py::to_pdf`, dependency-free PDF 1.4
writer): title, score/grade/verdict, severity breakdown, then one block
per finding with file:line, rule/CWE, snippet, why-it-matters, fix and the
fixed example — wrapped and paginated. The CLI accepts `-f pdf` too
(write with `-o`; binary is never printed to stdout).

## API integration boundaries (configuration still required)

No external API credentials were provided with the redesign brief, and
none are invented. The integration points that exist and their required
configuration:

| Capability | Endpoint(s) | Required env | Behaviour until configured |
|---|---|---|---|
| AI recommendations | `POST /api/scans/{id}/ai-review` | `AI_ENABLED=true`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL` | `503` with a clear message; UI disables the button and says so |
| OAuth sign-in | `/api/auth/oauth/{provider}` | per-provider `*_CLIENT_ID/SECRET` (+ Apple team/key) | provider buttons are **hidden** |
| Password reset / e-mail verification | `/api/auth/forgot`, `/api/auth/reset`, `/api/auth/verify` | `SMTP_HOST`, `SMTP_FROM`, `PUBLIC_ORIGIN` | honest "not configured" answer; admins can still reset passwords from the console |

All secrets are read server-side from environment variables only
(see `.env.example`, placeholders only). Nothing secret is served to the
browser, stored in `localStorage`, or committed.

## Deployment

Unchanged shape: one FastAPI app served by `api/index.py` on Vercel
(`vercel.json` copies the static site to `public/` at build time; no
build-config changes were needed for the new assets). Production data and
environment variables were not touched by this redesign. `SEED_DEMO`
now defaults to `false` — set it to `true` **only** for throwaway local
evaluation.

## Verification performed

- Full backend suite (`pytest`) — see the delivery report for the count.
- New `tests/test_pdf_report.py`: exporter emits `%PDF-…%%EOF`, the
  report endpoint returns `application/pdf` with a `.pdf` filename, the
  report is recorded in history and re-downloadable.
- Manual smoke over HTTP against a fresh database: register (first user =
  admin), duplicate registration → 409, wrong password → 401, login,
  snippet scan, ZIP upload scan, PDF/HTML/SARIF export, ticket creation,
  and role-guard checks.
- JavaScript syntax-checked (`node --check`) for all three bundles;
  landing/app served URLs verified for 200s including all logo assets.


## Admin Panel (`/admin`)

`/admin` serves a standalone admin panel (`aegis/static/admin.html`), separate
from the main `/app` workspace. Only an account with `role=admin` can sign in
there: non-admin credentials get an "Access denied" screen and are never given
a panel session, and every `/api/admin/*` endpoint independently returns 403
for non-admins. The panel (overview stats, user role/activation/password
management, projects, scans, tickets, activity log) uses its own token storage
(`aegis.admin.tokens`), so panel sign-in does not affect a main-app session.

Guaranteed admin account: set `ADMIN_PASSWORD` in the server environment
(Vercel → Project → Settings → Environment Variables → Production); optional
`ADMIN_EMAIL`/`ADMIN_NAME` default to `admin@aegis.dev` / `Admin`. On boot the app creates that account with role ADMIN
if it is missing, or promotes/activates it if present — without ever resetting
an existing password. The values are never committed to the repository
(placeholders only in `.env.example`). After changing environment variables,
redeploy so the new deployment picks them up.
