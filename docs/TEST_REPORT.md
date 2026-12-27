# TEST REPORT — AegisReview AI

Current test status with evidence. Updated per iteration.

## Iteration 9 — 2026-12-27 (final mandate)

- Suite 519 passed (ruff clean). Browser E2E pipeline live (3 prod runs;
  evidence artifacts). **P0: prod on SQLite fallback — DATABASE_URL password
  rejected** (see PRODUCTION_FAILURES PF-1); all remaining red gates trace
  to owner env actions PF-1/2/3/4.

## Iteration 8 — 2026-12-27 (flagship Google button)

- Suite **520 passed** (+1 markup test). Live preview: google:true, button
  markup served, GIS nonce 200.

## Iteration 7 — 2026-12-27 (email transports + live proof)

- **498 passed** (+4 transport tests). ruff clean.
- Live: forgot→email→reset→login verified end-to-end on the preview with the
  dev mail sink; anti-enumeration confirmed live (unknown address: same
  response, no mail). Prod: still honest-unconfigured until RESEND_API_KEY.

## Iteration 5 — 2026-12-27 (Google + Forgot Password completion)

- **494 passed** (+4: branded mail content, replay-after-use, weak-password
  422; +2 seam-updated flows). ruff clean.
- Live preview: forgot honest-unconfigured; 422 on short password; GIS-only
  providers true. Real SMTP delivery untestable from sandbox (no outbound).

## Iteration 4 — 2026-12-27 (Google Sign-In)

- **491 passed** (+6 OAuth integration tests). OAuth suite now 34 tests.
- Live verification: preview in GIS-only and full configuration states;
  prod honestly `google:false` until the owner sets GOOGLE_CLIENT_ID.

## Iteration 3 — 2026-12-27 (security response)

- Suite green including 3 new repo-hygiene tests (485 total).
- Smoke journey = 12 steps (adds pdf_report magic-byte check,
  project_history ownership-scoped listing).
- **Prod smoke run 52080128381: 11/12 PASS** — pdf_report 200, 4257 bytes,
  `%PDF-` magic ✓; project_history 200, 6 scans ✓; all functional flows ✓.
  Only `headers_and_busting` FAIL = PR-012 (prod aliased build predates
  #69; owner Vercel action pending — tracker PR-014).
- Credentials removed from prod-smoke.yml; probe-account-only policy pinned
  by tests. Rotation = owner env action (see tracker PR-015).

## Iteration 2 — 2026-12-27 (emergency schema recovery)

- **Full suite: 482 passed** (152.9 s), ruff clean.
- vercel.json validated (28-char buildCommand, config preserved); build
  script exercised twice locally (bust + idempotency + SHA override).
- Deploy status: verified via prod smoke after merge (headers_and_busting
  step is the fresh-build marker). No fake deploy claims.

## Iteration 1 — 2026-12-27

- **Full suite: 482 passed** (167 s), ruff clean. Growth: 479 → 482 (+3).
- New coverage: security headers on API+pages; asset cache-busting
  (idempotency, SHA-priority, bare-asset equivalence); build-time sed
  validated locally (bust + idempotent second pass).

## Production verification

| Check | Evidence |
|-------|----------|
| Full smoke 10/10 PASS | run **51990442516** (`results/prod_smoke.json`), 2026-12-26 |
| Health probe | `status=ok, postgresql, fallback=false, schema_probe=ok, pooler.supabase.com` |
| Headers live | pending this iteration's deploy → verify `x-content-type-options` on `/app` |
| Cache busting live | pending this iteration's deploy → verify `?v=` on `/app` asset refs |
| Post-iteration smoke | run id recorded here after deploy |

## Suite composition (482)

| Area | Files |
|------|-------|
| API surface | `test_api.py` (57 — ZIP guards, smoke-adjacent flows, headers, busting) |
| Platform/admin | `test_platform.py`, `test_platform_upgrade.py` |
| RBAC | `test_rbac_matrix.py` (12), `test_super_admin_rbac.py` (32) |
| Auth/OAuth | `test_auth_flows.py`, `test_seo.py` |
| Database | `test_database.py`, `test_schema_drift.py` (3) |
| Product/AI | `test_api_product.py`, `test_byok_ai_provider.py`, `test_background_jobs.py`, `test_repofetch.py`, `test_rbac_matrix.py` |

## Gates (CI)

- pytest + ruff + pip-audit (known-CVE gate) + RLS checks — `ci.yml`.
- Load test: staging-only k6 (9854 req, 87.9 req/s, 0 failures, p50 9 ms /
  p95 66 ms) — `docs/performance/`.
- Prod smoke: `prod-smoke.yml` — evidence-committing, fails only after
  committing artifacts.
