# TESTING — AegisReview AI

**Current suite: 371 tests, all passing** (`/tmp/venv/bin/python -m pytest -q`, ≈2 min).

## Layers

| Layer | What | How |
|-------|------|-----|
| Unit/API | FastAPI TestClient against an isolated per-session SQLite (`tests/conftest.py` sets `DATABASE_URL` before app import). Covers auth, RBAC, reviews, BYOK, engine, uploads, reports. | `pytest -q` |
| Engine | Rule-by-rule deterministic scanner tests, suppression syntax, baseline/diff logic. | `pytest tests/test_engine.py` |
| Security | Permission matrix enforced by real endpoints; no RLS bypass; key isolation (cross-user 403/404; no key material in any response); admin cannot fabricate verdicts. | `pytest tests/test_super_admin_rbac.py tests/test_byok_ai_provider.py tests/test_human_review.py` |
| Frontend (real browser semantics) | jsdom harness (`runScripts:'dangerously'`, real unmodified `app.js`, live HTTP server on 127.0.0.1:8123, real fetch). | see "Frontend harness" below |
| Production | Read-only public endpoints via external fetch. | `GET /api/health`, `/api/ai/providers` on the live domain |

## Human-review journey test (the core differentiator)

Backend: `tests/test_human_review.py`
- request creation (+ ownership, 409 on second open review, cross-user 404)
- assignment (admin-tier; non-developers rejected; Support 403)
- visibility (assigned developer sees source; **unassigned developer → 404**; requester cannot see internal notes)
- verdicts (verified/false_positive/needs_more_info; attribution; idempotent re-verdict; **admin 403**; foreign finding 404; closed review 409)
- completion (unjudged findings revert to `automated`; requester-only cancel; request-info flow)
- conversation (requester↔developer; outsider 404)
- developer queue + role gate (user 403)
- layer separation (clean scan never implies verification; automated findings labelled; retest tracking)

Frontend: `.cache/uitest/assert_reviews.js` — 36 assertions across three acts:
1. **User**: scan page review panel → request dialog → review thread rendered.
2. **Developer**: dashboard "Reviews to verify" tile → queue → code evidence → verdict chips → save verdict → internal note → complete with summary.
3. **User**: "Verified by Developer" badge on the finding; closed review rejects messages (409); internal note hidden; attribution recorded.

## Running the frontend harness

```bash
# 1. fresh smoke DB + server on 8123 (port 8000 is occupied in the dev sandbox)
rm -f /tmp/review_smoke.db
DATABASE_URL="sqlite:////tmp/review_smoke.db" SECRET_KEY="review-smoke-secret" \
ALLOW_REGISTRATION=true SEED_DEMO=false \
SUPER_ADMIN_EMAIL="rev-super@test.dev" SUPER_ADMIN_PASSWORD="Sup3r-Str0ng-Pass!" SUPER_ADMIN_NAME="Root" \
/tmp/venv/bin/python -m uvicorn aegis.api.app:app --host 0.0.0.0 --port 8123 &

# 2. seed accounts + a vulnerable scan (see harness header)
#    register review-user@test.dev / SmokeUser!2026
#    create rev-admin@test.dev (admin) and rev-developer@test.dev (developer) via /api/admin/users
#    POST /api/scans/snippet with the vulnerable fixture

# 3. run
cd .cache/uitest && node assert_reviews.js
```

Other harness scripts (BYOK era): `assert.js` (24/24 provider config), `assert_staff.js` (staff dashboards 34/34), `assert_dash.js`, `assert_scan.js` (14/14 scan AI panel).

## Conventions / pitfalls learned (keep following these)

- Function-scoped fixtures share one SQLite DB: staff-creation helpers must tolerate 409 and log in instead.
- A `db.flush()` is not a commit — reading through the API afterwards requires `db.commit()`.
- jsdom: use `runScripts:'dangerously'` + `resources:'usable'` against the REAL `/app` HTML; assign `window.fetch` to nodeFetch with the BASE prefix; re-dispatch `DOMContentLoaded` after load.
- Tests assert on key material and field names, not `"api_key" not in json` (a sanitized error category legitimately contains that substring).
- Never weaken an assertion to pass a run — fix the code or the test's premise, and record which.
