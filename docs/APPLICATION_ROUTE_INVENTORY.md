# APPLICATION ROUTE INVENTORY (verified 2026-12-27)

Pages (served HTML shells; SPA renders role dashboards):
- `/` landing · `/app` (+`/app/{page}` deep links) · `/admin` admin panel ·
  `/superadmin` super-admin console · `/settings/ai-provider` BYOK UI ·
  SEO pages: /features /how-it-works /security-guide /about /contact /trust
  /documentation · `/robots.txt` · custom 404.

API (FastAPI; every route authenticated+authorized server-side unless noted):
- health: GET /api/health (public, honest)
- auth: register/login/refresh/logout/me/change-password/forgot/reset/
  verify(+resend)/onboarding(+complete)/developer-request(+status/resubmit)
- OAuth: GET /auth/oauth/{provider} → provider → /callback (PKCE, CSRF
  state cookie) · POST /auth/oauth/exchange · GIS: GET/POST
  /auth/google/gis-nonce|gis
- projects: CRUD + health history; scans: snippet/upload/repo + list +
  detail + delete; findings: list + patch (triage/verification)
- reports: POST /api/scans/{id}/reports (html|md|sarif|json|pdf) + list +
  download
- AI (BYOK): provider config CRUD + test-connection + ai-review (own key)
- developer: review queue + review actions (permission reviews.perform)
- admin: settings/diagnostics/users(+password reset)/developer approvals/
  logs (permission platform.*)
- support: tickets + messages (scoped per role)
- notifications, audit (system_logs), stats, jobs (optional Redis)

Full param/response detail: docs/05-api-reference.md. OpenAPI: /openapi.json
(auth-gated). Every route above has API tests (suite 519).
