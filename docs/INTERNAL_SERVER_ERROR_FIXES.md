# Internal Server Error & Error-Handling Fixes

Every error path below was reproduced against a live server before and after the fix. Statuses are the server's real responses; no error is hidden or converted into a fake success.

## Fixed this round

### 1. `405 Method Not Allowed` on `GET /api/projects/{id}`
* **Symptom:** the API probe's route sweep recorded 405 where a GET should exist; any client fetching one project failed.
* **Root cause:** the route had never been implemented (only the list + create + PATCH routes existed).
* **Fix:** implemented `GET /api/projects/{id}` (owner / assigned Developer / platform admin; 404 otherwise so existence is not leaked).
* **Verified:** owner 200 with `owner_name`/`unread_messages`; unassigned Developer 404; admin 200.

### 2. Dependency findings carried non-canonical rule ids (`DEPS-001`) — broke source identification and catalog joins
* **Symptom:** uploaded `requirements.txt` with `flask` / `requests>=2` produced findings with `rule_id="DEPS-001"` while the catalog rule is `AEGIS-DEPS-001`; the manifest-only exclusion set and the new source labels could not match.
* **Root cause:** `aegis/engine/deps.py::_classify()` and two `package.json` branches built ids without the `AEGIS-` prefix.
* **Fix:** canonical ids emitted everywhere in `deps.py`; derivation tolerates legacy rows (`DEPS-*` accepted as dependency findings); regression tests updated.
* **Verified:** fresh scan returns `AEGIS-DEPS-001/002 → dependency`, static rules → `static`; a legacy row explicitly set to `DEPS-001` still maps to `dependency`; `tests/test_platform_upgrade.py` 11 passed.

### 3. `403` for ticket creators replying to / closing their own tickets
* **Symptom:** creator answering support (or confirming resolution) got 403 from the Support-only `/respond` and `/status` routes — a functional dead end, not just an inconvenience.
* **Root cause:** the ticket lifecycle only modelled staff actions.
* **Fix:** creator-scoped `POST /api/tickets/{id}/messages` and `POST /api/tickets/{id}/close` (see [`COMPLETE_APPLICATION_AUDIT.md`](COMPLETE_APPLICATION_AUDIT.md) D2).
* **Verified:** creator 201/200; non-creator 404; closed ticket rejects replies/closes with 409.

### 4. UI-only: chat thread never loaded from the SPA (looked like an API failure to users)
* **Symptom:** jsdom harness clicked a conversation and got the failure state "Could not load conversation — Project not found" although direct API calls worked.
* **Root cause:** the conversation list bound `data-chat-project="${p.id}"` while `/api/chat/unread` returns `project_id`; the SPA requested `/api/projects/undefined/messages` → 404.
* **Fix:** bind to `p.project_id`.
* **Verified:** harness — thread loads, message send persists server-side, unread badge updates.

## Existing error paths re-verified as correct (no change)

| Path | Response | Why it is correct |
|------|----------|-------------------|
| AI review with no provider configured | **503** + "No AI provider is configured for your account. Add your own API key in Settings → AI Provider to enable AI-assisted reviews — rule-based scanning keeps working without one." | fail-closed BYOK contract; the message tells the user exactly what to do; static scanning is untouched. |
| AI provider connection test against a bad endpoint | **200** with `status:"failed"`, sanitized `error_category`, `http_status` in the body | the *test request* succeeded; the *connection* failed — the UI renders the truth from the payload. Keys never appear anywhere in the payload or logs. |
| Invalid ZIP upload | **400/422** with a specific message (archive guards: traversal, bomb, size caps) | re-verified in the 118-check probe. |
| Wrong password / anonymous access | **401** (never 500); repeated failures rate-limited **429** after 10 in 60s | re-verified in the probe. |
| Cross-user access (scan/project/review/ticket) | **404** where existence must be hidden, **403** where the refusal itself is informative | re-verified in the probe's IDOR section. |

## Error-handling invariants (unchanged, still enforced)

1. No endpoint returns mock success on failure — every failure path raises with a meaningful message.
2. Stack traces never reach responses; details go to server logs / `system_logs` for staff.
3. Secrets are never included in any error (AI keys are masked everywhere; `ProviderCredentials.__repr__` redacts by construction).
