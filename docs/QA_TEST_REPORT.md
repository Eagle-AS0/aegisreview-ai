# QA Test Report — v2.4.0 (functional-audit round)

**Executed:** 2026-12-24, against a live uvicorn server (SQLite probe DB) + jsdom harnesses + full pytest.
**Test levels:** A = unit/pytest · B = API integration (probe/smoke) · C = UI jsdom harness · D = security (IDOR/escalation/abuse) · E = production live checks.
**Statuses:** PASS / FAIL / BLOCKED / NOT TESTED. Nothing is marked PASS that was not executed.

## 1. Test results

| # | Area | Level | Test | Status | Evidence |
|---|------|-------|------|--------|----------|
| 1 | Backend suite | A | pytest full suite | **PASS** | 376 passed (2 upstream warnings: duplicate OpenAPI op-id, pytest warning) |
| 2 | Auth | B | login all 4 roles + Super Admin | **PASS** | probe: 200 ×5 |
| 3 | Auth abuse | D | anon access; wrong password ×2; rate limit after 10/60s | **PASS** | 401 / 401 / 429 observed |
| 4 | Scan upload | B | valid ZIP scan (findings + score) | **PASS** | probe + smoke: findings returned with `source` field |
| 5 | Upload abuse | D | invalid/corrupt ZIP | **PASS** | 400/422 with specific message |
| 6 | Dependency findings | B | unpinned/open-ended `requirements.txt` | **PASS** | `AEGIS-DEPS-001/002` with `source="dependency"` |
| 7 | Source labels | B/C | static vs dependency derivation; legacy `DEPS-*` rows | **PASS** | smoke + harness; legacy row tolerance test |
| 8 | Single project | B/C | `GET /api/projects/{id}` owner/dev/admin/stranger | **PASS** | 200/404/200/404 |
| 9 | Chat | B | post/read/stamp/unread; support 404; empty body 422 | **PASS** | smoke §2 (9 checks) |
| 10 | Chat UI | C | list, thread, send, badges, role chips, failure panel | **PASS** | harness 12/12 in section |
| 11 | Ticket creator reply/close | B | creator reply (open→queue), respond→reply→open, close, double-close, interloper | **PASS** | smoke §3 (7 checks) |
| 12 | Ticket creator UI | C | reply box, close button, no staff respond box, persistence | **PASS** | harness ticket section 6/6 |
| 13 | Fix-loop transitions | B | 9 status moves incl. invalid (409) and wrong-role (403) | **PASS** | smoke §4 |
| 14 | Fix-loop UI | C | Start review → Under review → Fix Suggested prompt | **PASS** | harness review section 4/4 |
| 15 | AI transparency | B/C | config page fields; 503 fail-closed; 200+failed test; "AI suggestion · unverified" labels | **PASS** | probe + harness |
| 16 | IDOR | D | cross-user scan/project/ticket/report access (user↔user, dev, support) | **PASS** | probe IDOR section: all 404/403 as designed |
| 17 | Role escalation | D | user→admin endpoints; admin→role-write/super-admin surfaces; admin→verdict; support→admin | **PASS** | all refused (403/404) |
| 18 | Key leakage | D | responses/logs/PDF free of key material; masked identifier only | **PASS** | probe + BYOK unit tests (376 incl. these) |
| 19 | Page routes | B | 18 routes + unknown-page 404 | **PASS** | probe page sweep |
| 20 | Console health | C | 6 public pages, no jsdom/console errors | **PASS** | console_check.js |
| 21 | Regression UI | C | 23 UI-feedback checks | **PASS** | assert_ui23.js |
| 22 | Feature harness | C | 27 checks (chat/tickets/labels/fix-loop/route) | **PASS** | assert_audit_features.js |
| 23 | Production live | E | Vercel deployment re-verification of new endpoints | **BLOCKED → pending deploy** | see §3 |

## 2. Defects found by testing → all fixed & re-verified
D1 missing single-project route · D2 ticket-creator dead end · D3 `DEPS-001` non-canonical rule ids · D4 chat thread `p.id` binding · D5 missing `send` icon. Details + verification in [`COMPLETE_APPLICATION_AUDIT.md`](COMPLETE_APPLICATION_AUDIT.md).

## 3. Blocked / not testable here
| Item | Status | Reason |
|---|---|---|
| Production (Vercel) verification of v2.4.0 endpoints | **BLOCKED** until the merged build deploys | production serves the last merged release; live check will be re-run via `fetch_page` on `/api/health` + `/` after merge |
| Real LLM end-to-end review (billable provider call) | **NOT TESTED** in this session | requires a real user key; the fail-closed path (503) and the test-connection failure path (200+failed) were verified instead — by design, no keys exist in the sandbox |
| E-mail delivery (verification/reset) | **BLOCKED** | SMTP credentials are deployment env; unit-level tests cover the flow |
| “PR” for Support | **BLOCKED on clarification** | term undefined anywhere in the repo — flagged in [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md), no code invented |

## 4. Load/edge behaviours verified
* 500-message thread cap (`limit(500)`) — code-level guard; UI sorts ascending.
* 4000-char chat/ticket message cap (server + UI `maxlength`).
* Rate limits: login 10/60s (429 observed), AI calls hourly throttle (existing).
