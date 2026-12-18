# 09 — Troubleshooting

Real problems and their actual fixes. Nothing here hides errors — the app
always shows the server's message.

## Sign-in and accounts

| Symptom | Cause | Fix |
|---|---|---|
| "Incorrect email or password" | Wrong credentials (also shown for unknown emails — no account enumeration) | Use a demo account from the login panel, or ask an admin to reset your password |
| "This account is disabled" | Admin deactivated the account | Admin → Users & roles → **Enable** |
| "Your session expired. Please sign in again." | Refresh token expired (14 days) or was revoked | Sign in again — the app returns you to the sign-in screen automatically |
| "Registration is disabled" | `ALLOW_REGISTRATION=false` | Admin must create/enable accounts |
| New account cannot see admin pages | Self-registration always creates the `user` role **by design** | An admin promotes you (Users & roles) |
| Forgot password? | No email service exists in this stack | Ask an admin: Users & roles → **Reset password** |

## Scans and uploads

| Symptom | Cause | Fix |
|---|---|---|
| Upload rejected with a size error | ZIP larger than `MAX_UPLOAD_MB` (default5 MB) | Split the archive or raise the env var |
| Repository scan fails | URL unreachable, private, or larger than `MAX_REPO_MB` | Use a public HTTPS URL, or upload a ZIP instead |
| Scan finds nothing | Unsupported language or empty input | Check the Rule catalog / Languages page for supported types |
| CI gate returns `409` | Policy budgets exceeded (criticals, score floor, score drop) | The response body lists each reason — fix findings or adjust the policy |

## Reports

| Symptom | Cause | Fix |
|---|---|---|
| No "PDF" format offered | By design: exports are HTML, Markdown, JSON, SARIF | Preview the HTML report with **View** → **Print / Save as PDF** (browser print), or use Markdown/JSON/SARIF |
| Report missing from the list | Reports belong to the user who generated them (admins see all) | Generate again from the scan, or check Admin console → Reports |
| Print dialog prints the whole app | Printing must start from the report viewer | Reports → **View** → **Print / Save as PDF** |

## AI review

| Symptom | Cause | Fix |
|---|---|---|
| `503` from AI review | No provider configured — the API answers honestly instead of faking results | Set `AI_ENABLED=true` + `AI_API_KEY` (+ optional `AI_BASE_URL`/`AI_MODEL`), or keep using the deterministic engine |
| AI data sent without consent | Blocked by design | Data leaves the server only when the consent checkbox is ticked |

## Database

| Symptom | Cause | Fix |
|---|---|---|
| Tables missing in Supabase | App hasn't booted against that database yet, or the Vercel integration points elsewhere | Check `POSTGRES_URL` (Supabase integration) — any request to the app creates/extends the schema automatically (`_ensure_schema`) |
| Column missing after an update | Old database + new code | Just start the app — additive `ALTER TABLE` migrations run on boot |
| Local dev data looks fresh | Local runs use SQLite `aegis.db` | Delete `aegis.db` to reset, or set `DATABASE_URL` to Postgres |

## Deployment

| Symptom | Cause | Fix |
|---|---|---|
| Login500 in production | Missing `SECRET_KEY` or DB URL (historical issue, fixed) | Verify env vars: `SECRET_KEY`, integration `POSTGRES_URL` |
| Stale UI after a push | CDN/browser cache | Hard-refresh; confirm the deployment SHA in the Vercel dashboard |
| `git` not found during repo scan | Serverless runtime has no git binary | Handled — the app falls back to pure-Python `dulwich` |
| Team alias URL asks for Vercel login | Deployment protection wall on the team alias | Use the production domain `https://aegisreview-ai.vercel.app` (public) |

## Browser console

The frontend is expected to run with **zero console errors** (verified by
`deploy/role_smoke.py` and `deploy/ui_check.py` for every role). If you see
one:

1. Note the exact message and the page/role.
2. Reproduce in a fresh private window (stale tokens are the usual cause).
3. The `401` you see while typing a *wrong* password on the login form is
   the server correctly rejecting it — not a bug.
