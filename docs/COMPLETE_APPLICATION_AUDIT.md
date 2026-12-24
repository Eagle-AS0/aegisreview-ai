# Complete Application Audit — AegisReview AI v2.3.0 → v2.4.0

**Date:** 2026-12-24 · **Scope:** full functional audit (every API route from every role, page routes, upload/IDOR/security gates), backend repair, role workflows (chat, ticket lifecycle, fix-verification loop), documentation.
**Rule honoured throughout:** audit first, fix highest-impact failures first, no UI redesign, no fake functionality, every claim in this file is backed by an executed check.

---

## 1. Method

Two layers of verification were executed against a live server (uvicorn, SQLite probe database, all four roles + Super Admin seeded via the API):

1. **API probe** — `.cache/uitest/probe_api.py`, **118 checks**: every GET route under every role, cross-user IDOR gates, role-escalation attempts, ZIP upload + invalid-upload rejection, v1 API-key flow, all 18 page routes, auth gates (anon, wrong password). Probe source is in the repository (`.cache/uitest/`).
2. **Feature harness** — `.cache/uitest/assert_audit_features.js`, **27 checks**: the real SPA (`app.js` + `api.js`) booted in jsdom against the live server with a real logged-in session, exercising chat, ticket creator UI, finding source labels, the developer fix-loop and the single-project route end-to-end.
3. **Regression harnesses** — `assert_ui23.js` (all 23 UI-feedback checks re-verified), `console_check.js` (no console/jsdom errors), and the full pytest suite (**376 passed**).

## 2. Findings

### 2.1 Real defects found → fixed (all verified fixed by re-running the probe)

| # | Defect | Root cause | Fix | Evidence |
|---|--------|-----------|-----|----------|
| D1 | `GET /api/projects/{id}` did not exist (405) — clients could not fetch a single project with its metadata/unread count | route simply missing | new `project_detail` route; visible to owner, assigned Developer, platform admins; others get **404** (existence hidden) | API smoke §1: owner 200, unassigned dev 404, admin 200; harness "GET /api/projects/{id} returns 200 for owner" |
| D2 | The **ticket creator** could not reply to or close their own ticket — `/respond` and `/status` are Support-only (403), so a user with a question could never answer support or confirm resolution | creator path never built (PDF DFD only modelled staff actions) | new `POST /api/tickets/{id}/messages` (creator-only reply; flips `responded`→`open` so the reply returns to the support queue) and `POST /api/tickets/{id}/close` (creator-only; 409 if already closed). Non-creators get **404** (existence hidden) | API smoke §3 (7 checks incl. 404 interloper, 409 after close); harness ticket section 6/6 |
| D3 | Dependency findings were stored with rule ids **`DEPS-001`/`DEPS-002`** while the rule catalog and `MANIFEST_ONLY_RULES` use **`AEGIS-DEPS-001/002`** — ids didn't match, and finding-source identification couldn't key on them | `_classify()` and two `package.json` branches emitted unprefixed ids | `aegis/engine/deps.py` now emits the canonical `AEGIS-DEPS-001/002` everywhere; finding-source derivation accepts the legacy unprefixed form too (old rows) | live scan: `AEGIS-DEPS-001/002 → source="dependency"`, `AEGIS-SQLI-001 → "static"`; `tests/test_platform_upgrade.py` updated (11 passed) |
| D4 | Chat conversation rows bound to `p.id` (undefined) instead of `p.project_id` — the thread never loaded from the UI ("Project not found") even though the API worked | `/api/chat/unread` returns `project_id`; template used the wrong key | corrected binding in `renderChat` | caught **only** by the jsdom feature harness — API smoke passed, UI failed; re-run: thread loads, send works |
| D5 | `UI.icon('send')` referenced an icon that didn't exist in the icon map (empty glyph on the ticket reply button) | icon map lacked the new entry | `send` paper-plane icon added | harness ticket section passes |

### 2.2 Probe flags that are **by design** — deliberately NOT "fixed"

| Flag | Why it is correct |
|------|-------------------|
| `/api/admin/roles`, `/api/admin/platform`, `/api/admin/api-customers` return 403 for plain admins | Super-Admin-only surfaces (exactly-one-Super-Admin model). The probe used the ADMIN role; SUPER_ADMIN passes. |
| `POST /api/scans/{id}/ai-review` returns **503** when no provider is configured | fail-closed BYOK contract: no key → no AI call → honest 503 with an actionable message ("No AI provider is configured for your account. Add your own API key in Settings → AI Provider…"). Static scanning is unaffected. |
| `POST /api/ai-provider/test` returns 200 **with `status:"failed"` + error fields** in the body | a *connection test that ran and failed* is a successful test request; the status lives in the payload where the UI renders it truthfully. |

### 2.3 Unresolvable from any document — flagged, not invented

The audit prompt asks what "**PR**" means for the Support role. No document in the repository defines it (grep across all docs: no definition; the PDF data-flow diagram does not model a "PR" step for Support). Per instruction it is **flagged for clarification** in [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) — no "pull-request" or other meaning was invented for it.

## 3. What was added (feature work from the audit prompt)

* **Project chat** (`§7`): `project_messages` table + `GET/POST /api/projects/{id}/messages` + `GET /api/chat/unread` + sidebar Chat view with unread indicators; participants = owner + assigned Developer + platform admins (support and strangers get 404). Reading the thread stamps `read_at` on received messages. See [`CHAT_SYSTEM.md`](CHAT_SYSTEM.md).
* **Fix-verification loop** (`§6`): review statuses extended with `fix_suggested / fix_submitted / verification_in_progress / resolved / reopened`; server-side transition rules (`REVIEW_TRANSITIONS`) reject invalid moves with **409** and wrong-role moves with **403**; the requester may only mark `fix_submitted`. See [`DEVELOPER_WORKFLOW.md`](DEVELOPER_WORKFLOW.md).
* **Finding source identification** (`§4`): every finding payload now carries `source`/`source_label` — `static` (Static scanner) or `dependency` (Dependency analysis) derived from the rule id; AI output is never a Finding — it stays a labelled "AI suggestion · unverified" panel; human verification is a separate, attributed badge. Rendered in scan detail and review threads.
* **Ticket creator lifecycle** (`§10`): reply + close for creators, wired into the ticket UI with a "Close ticket (resolved)" action.
* **Single project view**: `GET /api/projects/{id}` with owner/assignment/unread fields.

## 4. Verification summary (all executed; numbers from this session)

| Suite | Result |
|---|---|
| pytest (unit + API + security tests) | **376 passed** (2 unrelated warnings: duplicate OpenAPI operation id, upstream) |
| API probe (118 checks, all roles + IDOR + upload + pages) | all PASS; 2 real defects found → fixed → re-verified |
| New-feature API smoke (chat perms/unread, ticket creator flow, 9 transition checks, source labels) | **all PASS** |
| jsdom feature harness (real SPA, 27 checks) | **27/27 PASS** |
| UI-feedback harness (23 changes) | all PASS |
| Console monitor (6 public pages) | no errors (Google-Fonts link warning is filtered noise) |

## 5. Remaining work / limitations

See [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) — nothing discovered by this audit remains unfixed; the open items are clarifications and deployment-side configuration, not code defects.
