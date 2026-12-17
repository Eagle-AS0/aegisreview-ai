# AEGISREVIEW AI — Requirements Audit (PDF ↔ Implementation)

Primary source: `AegisReview AI.pdf` (56 pages, LJ Polytechnic, 2026–2027).
Implementation source: this repository, branch `main` (HEAD `70946c1`), plus
reference inspection of branch `V2-implement` (legacy prototype).

Status legend: **COMPLETE** (implemented *and* test-verified) · **PARTIAL**
(implemented, gaps remain) · **BROKEN** (exists, does not work) · **MISSING**
(not implemented) · **NOT VERIFIED** (blocked on external config/dependency).

---

## 1. PDF Requirement Checklist (Phase 1)

### 1.1 Modules (user-specified 15 + PDF chapters)

| # | Module | PDF evidence | Requirement summary |
|---|--------|--------------|---------------------|
| M1 | User Management | §4.1.2/4.1.9 `users`, DFD User | Register, login, profile (name, email, role, status, phone, bio), account status |
| M2 | Admin Management | §2.1.1, DFD Admin, TOC | Manage users, projects, supported languages, analysis records; monitor activity; review stored results |
| M3 | Developer Dashboard | DFD Level 1 Developer | View projects, review code, update profile, raise support ticket |
| M4 | Support Management | DFD Level 1 Support, §4.1.6 | Receive tickets, respond, set status (open/responded/forwarded/closed), close |
| M5 | Authentication & Authorization | §2.1.2 (RBAC), Ch.6 | Secure auth, role-based access enforced server-side |
| M6 | Project Management | §2.1.1, DFD User 3.0 | Create/manage projects (name, description), ownership |
| M7 | Project / Source Code Upload | §2.1.1, §4.1.10 `project_files` | Upload files or ZIP, choose supported language, start analysis |
| M8 | Code Review | §2.1.1, `code_reviews` | Issue descriptions, severity, affected files, recommendations |
| M9 | Security Vulnerability Analysis | §2.1.1, `security_findings` | Detect vulnerabilities, security score |
| M10 | AI Recommendations | §2.1.1, DFD Admin 5.0 AI Review, `ai_recommendations` | AI-assisted review producing recommendations |
| M11 | Project Health Score | §2.1.1, `project_health_scores` | Overall project health score, visible to user |
| M12 | Analysis History / Logs | §2.1.1, `analysis_logs`, `system_logs` | Persist project info, detected issues, review results; admin monitoring |
| M13 | Report Generation | §2.1.1, DFD Admin 6.0, `reports` | View + generate detailed review report; admin manages reports |
| M14 | System Notifications | `system_notifications` / `analysis_notifications` | Notify users of analysis/ticket events; read/unread |
| M15 | Supported Programming Languages | §2.1.1 ("select supported programming languages") | Language list selectable at upload; admin-managed |

### 1.2 Roles and workflows (DFDs, Ch.3)

| Role | PDF workflow |
|------|--------------|
| **Admin** | Manage Projects → Code Analysis → AI Review → Manage Reports; manage users/projects/languages/analysis records; monitor activity (§2.1.1); fetch tickets |
| **User** | Create Project → Upload Source Code/Project Files → Code Analysis Request → Code Review; raise tickets; view reports |
| **Developer** | View Projects → Review Code → Update Profile → Raise Support Ticket |
| **Support** | Receive Support Ticket → Ticket Status → Respond to Ticket → Close Ticket |

### 1.3 Database dictionary (§4.1, 12 tables as written)

`admin`, `users` (defined **3×**), `support_tickets` (defined **2×**),
`analysis_results`, `support_team` (defined **2×**), `system_logs`,
`project_files` (defined **2×**), `analysis_notifications`.

TOC/ER-diagram entity list (different set): `admins`, `projects`,
`code_reviews`, `security_findings`, `ai_recommendations`, `analysis_results`,
`project_health_scores`, `reports`, `users`, `analysis_logs`,
`supported_languages`, `system_notifications`.

### 1.4 Technical specification (Ch.5)

FastAPI + Uvicorn backend; PostgreSQL; HTML5/CSS3/Tailwind; Python +
TypeScript/JavaScript; frontend described both as "React" (§2.4.1) and
"HTML, CSS, JavaScript" (§5.4.1); VS Code; draw.io/PlantUML.

### 1.5 Testing (Ch.6)

White-box (backend logic, APIs, DB, auth, analysis functions, AI modules) and
black-box (registration/login, upload, analysis start, findings view, AI
recommendations, health score, report generation, notifications).

---

## 2. PDF-internal inconsistencies (flagged, not silently changed)

| # | Inconsistency | Implementation decision |
|---|---------------|-------------------------|
| I1 | TOC/ER table list ≠ §4.1 dictionary tables (two different designs) | Implemented the **union**: engine-native tables (`scans`/`findings`) map to `code_reviews`/`security_findings`/`analysis_results`; added the missing ER entities (`supported_languages`, `system_notifications`, `project_health_scores`, `reports`, `analysis_logs`→`system_logs`). Mapping documented in §5 below. |
| I2 | `users` defined 3× with different fields (phone/bio/status/reset_token vary) | Single `users` table with the superset of safe fields (role, is_active, phone, bio). `reset_token` omitted — password reset requires email delivery (no mail service in scope); admin password reset provided instead. |
| I3 | `support_tickets` defined 2× (`id` vs `ticket_id`; statuses differ) | One `support_tickets` table; status enum from §4.1.6: **open / responded / forwarded / closed** (the richer of the two definitions; DFD only shows open/responded/closed — forwarded kept because the DB enum includes it). Single `response` field per PDF (no separate message thread). |
| I4 | `support_team` defined 2×; one duplicates `users` (name/email/password/role) | Support is a **role on `users`** (consistent with §4.1.11 role enum `('admin','support')` and with avoiding two identity stores). No separate `support_team` table. |
| I5 | `system_logs.role` enum `('admin','user','support')` omits `developer` (DFD has Developer) | Role enum is `admin / user / developer / support` — the four DFD roles win over the stale enum. |
| I6 | Tech stack: "React" (§2.4.1) vs "HTML, CSS, JavaScript" (§5.4.1); repo ships vanilla JS SPA | Kept the **existing working vanilla-JS SPA** (architecture preservation). No React rewrite — flagged as documentation drift. |
| I7 | PostgreSQL (§5.4.2) vs SQLite default in repo | `DATABASE_URL` configurable; docker-compose uses PostgreSQL 16. SQLite remains the zero-config dev default. |
| I8 | "AI-powered" throughout vs repo engine "no LLM, no API key" (deterministic) | Implemented a real, **opt-in** AI review module (OpenAI-compatible API, per-request consent, config-gated). Deterministic engine stays the default path; AI results only ever come from the configured provider — never faked. |
| I9 | §4.1.8 `project_files.prediction_id` (typo for project_id) | Uses `project_id`/`scan_id` proper FKs. |
| I10 | Class/ER/DFD figures are images (not machine-readable) | Requirements taken from figure captions + surrounding text + table list. |

---

## 3. Phase 3 — Requirement vs Implementation audit

Baseline (before this audit's fixes): tested against repo `main` @ `70946c1`,
pytest suite **151 passed** (executed locally), plus manual API inspection.

| Requirement | Expected functionality | Baseline status | Problem / evidence |
|-------------|------------------------|-----------------|--------------------|
| Login | Secure authentication (JWT, bcrypt) | **COMPLETE** | `test_register_login_refresh_flow`, `test_wrong_password` pass; refresh rotation works |
| Registration | Create account, duplicate rejection, validation | **COMPLETE** | `test_duplicate_email_rejected` passes; 409 on dup, 201 on create |
| Session management | Access + refresh tokens, expiry | **COMPLETE** | refresh endpoint tested; 12h access / 14d refresh |
| Logout / revocation | Invalidate sessions | **PARTIAL** | Frontend clears localStorage only; no server-side revocation (stateless JWT) |
| Password security | Hashing, no enumeration | **COMPLETE** | bcrypt cost 12, identical 401 for unknown email vs wrong password |
| Admin Dashboard | Full admin management | **PARTIAL** | Only `GET /api/admin/overview` (aggregate counts). No user management, no project/analysis browsing, no language management, no activity log view |
| User Dashboard | Project management + results | **COMPLETE** | Overview/findings/projects views backed by `GET /api/stats`, `/api/scans`, `/api/projects` |
| Developer Dashboard | View projects, review, profile, tickets | **MISSING** | No `developer` role existed; no profile update; no ticket raising |
| Support Dashboard | Ticket list/respond/status/close | **MISSING** | No ticket model, routes, or UI |
| RBAC | 4 roles, backend-enforced | **PARTIAL** | Only `user`/`admin` roles existed; admin dep tested (`test_admin_requires_admin_role`) |
| Project Upload | Full project (ZIP) + single files | **COMPLETE** | `test_zip_upload_and_zip_slip_protection`, `test_upload_rejects_oversized_payload` pass; zip-slip guarded |
| Language selection at upload | Choose supported language | **MISSING** | Auto-detect only; no `language` parameter on snippet/upload |
| Code Analysis | Analyze submitted code, files/lines | **COMPLETE** | 53 rules, taint tracing; `test_authenticated_scan_persists_with_full_detail` |
| Security Analysis | Detect SQLi/XSS/secrets/… with severity | **COMPLETE** | Engine test suite (107 engine tests) + fixtures cover 43 CWEs |
| AI Recommendations | AI review results stored | **MISSING** | No AI module, no `ai_recommendations` storage on `main` (legacy `V2-implement` had prototype code, weaker engine) |
| Health Score | Project health score + updates | **PARTIAL** | Scan-level score/grade/verdict implemented and tested; no project-level health score history table or endpoint |
| Analysis History/Logs | Persist analyses; admin monitoring | **PARTIAL** | `scans` table + list endpoint (user-visible history OK); **no** system-wide activity log for admin |
| Report Generation | Generate/download detailed reports | **PARTIAL** | HTML/SARIF/JSON/Markdown exports tested (`test_exports`); **no PDF**, no report history/`reports` table, no empty-analysis handling beyond "No findings" |
| Notifications | System notifications, read/unread | **MISSING** | No table, endpoints, or UI |
| Supported Languages | List + admin-managed | **PARTIAL** | 22 languages hardcoded in engine (works); no `supported_languages` table, no admin CRUD, not surfaced for selection |
| Profile Update | User/developer update profile | **MISSING** | No profile endpoint (PDF DFD Developer 4.0) |
| System activity monitoring | Admin sees who did what | **MISSING** | No `system_logs` |
| User status management | Admin activate/deactivate | **MISSING** | `is_active` column exists but no admin endpoint to change it |
| App startup / static UI | Landing + dashboard served | **COMPLETE** | `test_landing_is_served`, `test_dashboard_is_served`, `test_assets_are_served` pass |
| Docker / CI | Container + pipeline | **COMPLETE** | Dockerfile (non-root), docker-compose (Postgres 16), GitHub Actions CI present |
| DB vs Ch.4 dictionary | Schema parity | **PARTIAL** | 4 tables vs 12–22 documented — mapping in §5 |

---

## 4. Security audit (Phase 7 — final)

| Check | Result |
|-------|--------|
| Password hashing | ✅ bcrypt (72-byte truncate), cost 12 |
| JWT | ✅ HS256 only (algorithm pinned in `decode`), 12h access / 14d refresh, distinct `type` claim |
| RBAC enforcement | ✅ 4 roles; `admin_user`/`support_user` deps; 403s test-verified (TC-04, TC-05) |
| IDOR | ✅ scans/triage/reports/notifications/tickets scoped by owner; **new**: `project_id` attachment now ownership-checked (TC-22); ticket reads return 404 (no existence leak, TC-10) |
| SQL injection | ✅ SQLAlchemy ORM parameterization throughout |
| XSS | ✅ frontend escapes via `UI.esc` before interpolation; HTML reports escape all fields |
| CSRF | ✅ N/A — bearer-token API, no cookie auth |
| CORS | ⚠️ default `*` — documented; set `CORS_ORIGINS` for production deployment |
| File upload | ✅ 5 MB / 50 MB caps, content checks, temp dirs |
| ZIP slip / traversal | ✅ normalized-path guard + test with `../../../evil.py` |
| Zip bomb / exhaustion | ✅ entry count + uncompressed-size caps; repo throttle 10/h; AI throttle 10/h |
| Repo fetch SSRF | ✅ scheme/host allowlist, no credentials, no `ext::`, timeout, 10 hostile URLs tested |
| Secret management | ✅ auto-generated `SECRET_KEY` persisted `0600`; `.env` gitignored; no secrets in tree |
| Error leakage | ✅ generic 401s; AI provider errors mapped to clean 502/503 messages |
| AI privacy | ✅ consent required before any egress; credential snippets withheld; assignments redacted (TC-27); rate-limited |
| Dependency CVEs | ✅ `pip-audit` run: **fastapi 0.115.6 → 0.168.1, starlette → 1.10.0, python-jose → 3.5.0, python-multipart → 0.0.34** cleared all fixable advisories. 3 remain **with no upstream fix** (python-jose PYSEC-2026-4298, ecdsa PYSEC-2026-1325 ×2) — mitigated: HS256-only pinning (no ECDSA/RSA path used), ecdsa unused |

---

## 5. Table mapping: PDF dictionary ↔ implemented schema

| PDF table(s) | Implemented as | Notes |
|--------------|----------------|-------|
| `admin` (§4.1.1) | `users.role = 'admin'` | Single identity store (I4) |
| `users` (§4.1.2/9/13) | `users` | + `phone`, `bio`; `is_active` ≙ status |
| `support_tickets` (§4.1.3/6) | `support_tickets` | statuses open/responded/forwarded/closed (I3) |
| `support_team` (§4.1.5/11) | `users.role = 'support'` | (I4) |
| `analysis_results` (§4.1.4) | `scans` | score/status/counts ≙ security_score/overall_score/status |
| `code_reviews` (TOC/ER) | `scans` + `findings` | one scan = one review |
| `security_findings` (TOC/ER) | `findings` | severity, file, line, CWE |
| `ai_recommendations` (TOC/ER) | `ai_recommendations` | new — AI module output |
| `project_health_scores` (TOC/ER) | `project_health_scores` | new — per-scan project score history |
| `reports` (TOC/ER) | `reports` | new — generated report history |
| `analysis_logs` (TOC/ER) | `scans` (user) + `system_logs` (admin) | (I1) |
| `system_logs` (§4.1.7) | `system_logs` | actor, action, details, ip |
| `project_files` (§4.1.8/10) | `project_files` | metadata only — payloads are scanned in temp and discarded (privacy) |
| `supported_languages` (TOC/ER) | `supported_languages` | seeded from engine's 22 languages |
| `system_notifications` (TOC/ER) / `analysis_notifications` (§4.1.12) | `system_notifications` | title, message, is_read, scan link |

---

## 6. Final verification matrix (Phase 11 — after fixes)

Evidence key: **T** = pytest suite (180 passed, executed locally), **S** =
end-to-end smoke script against a live uvicorn server, **B** = Playwright
browser pass (14 screenshots in `ui_evidence/`, 0 console errors), **C** = CLI.

| Requirement | Baseline | Final status | Evidence |
|-------------|----------|--------------|----------|
| Authentication (login/register/refresh) | COMPLETE | **COMPLETE** | T: `test_register_login_refresh_flow`, S1–2 |
| Session/role management (4 roles) | PARTIAL | **COMPLETE** | T: TC-02…TC-06, S2, S13 |
| Admin Dashboard (users/languages/analyses/logs/projects/tickets) | PARTIAL | **COMPLETE** | T: TC-16, TC-28, TC-29; S9, S12; B 08/08b |
| User Dashboard | COMPLETE | **COMPLETE** | T: existing suite; B 02 |
| Developer Dashboard (profile, tickets, review) | MISSING | **COMPLETE** | T: TC-07, TC-02; B 09 |
| Support Management (queue, respond, status) | MISSING | **COMPLETE** | T: TC-08–TC-11; S8; B 06 |
| Project Upload (file/ZIP + metadata) | COMPLETE | **COMPLETE** | T: TC-23 + zip-slip tests; S7 |
| Language selection at upload | MISSING | **COMPLETE** | T: TC-15; S4; B (23 options) |
| Code Review / Security Analysis | COMPLETE | **COMPLETE** | T: 107 engine tests; C: self-scan 100/100, sample 40/100 |
| AI Recommendations | MISSING | **COMPLETE** (config-gated) | T: TC-24–TC-27; S11 (400/503 verified); B 12 (honest "not configured" UI). Live provider call = **NOT VERIFIED** (no API key available — by design nothing is faked) |
| Project Health Score (history) | PARTIAL | **COMPLETE** | T: TC-21; S5; B 05 (Health expand) |
| Analysis History / Logs (user + admin) | PARTIAL | **COMPLETE** | T: TC-28; S12 (16 log entries); B 08b |
| Report Generation (+history, 4 formats) | PARTIAL | **COMPLETE** | T: TC-17–TC-20; S10. PDF format = **NOT VERIFIED/omitted** (no PDF library in stack; HTML/MD/JSON/SARIF provided — documented decision) |
| System Notifications (read/unread) | MISSING | **COMPLETE** | T: TC-12, TC-13; S4; B bell badge |
| Supported Languages (admin-managed) | PARTIAL | **COMPLETE** | T: TC-14, TC-16; S9; B 08b |
| Profile update (DFD Developer 4.0) | MISSING | **COMPLETE** | T: TC-07; S3; B 09 |
| Backend-enforced permissions | PARTIAL | **COMPLETE** | T: TC-04, TC-05 + existing RBAC tests; S13 |
| Database vs Ch.4 dictionary | PARTIAL | **COMPLETE** (mapped, §5) | T: schema auto-created; S: all tables exercised; additive migration in `init_db()` |
| Docker / CI | COMPLETE | **PARTIAL → NOT VERIFIED** (build) | CI config reviewed; Docker engine unavailable in sandbox — Dockerfile unchanged, deps resolved from requirements.txt at image build |
| UI/UX (desktop + mobile, no console errors) | — | **COMPLETE** | B: 14 screenshots, 0 console errors/warnings |

### Test totals

| Suite | Count | Result |
|-------|-------|--------|
| Engine + API (pre-existing) | 151 | ✅ passed (re-run after every change) |
| Platform (new: roles/tickets/notifications/languages/reports/health/AI/admin/IDOR) | 29 | ✅ passed |
| **Total pytest** | **180** | ✅ **passed** |
| E2E smoke script (14 stages, live server) | 14 | ✅ passed |
| Browser pass (Playwright, 10 views + admin tabs + detail + mobile) | 1 pass | ✅ 0 console errors |
| CLI: sample scan / policy gate / self-scan / SARIF | 4 | ✅ 40/100 · exit 1 · 100/100 · valid SARIF |
