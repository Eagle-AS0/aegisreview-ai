# Security Review — Phase 12 (2026-12-26)

## Upload safety (verified)

- ZIP guards: file-size 5 MB (×10 for .zip), per-member 25 MB, file-count
  cap `MAX_ZIP_FILES=2000`; **zip-slip members are never extracted**, are
  reported as FileReport entries, and raise audit event `scan.upload_guard`;
  nested archives stay inert (BINARY_EXT list). Uploaded code is **never
  executed** — static analysis only. Evidence: `tests/test_api.py` ZIP suite
  (incl. `test_zip_upload_file_count_guard`,
  `test_zip_upload_blocks_path_traversal`,
  `test_zip_upload_nested_archive_is_not_extracted`) + prod ZIP step PASS.

## Secrets & credentials

- Tokens supplied only via workflow-dispatch inputs (owner-provided Vercel
  token used for diagnosis/repair runs; never committed).
- No credentials in the repo; push protection active (secret-shaped strings
  blocked); `/api/health` exposes booleans + hostname only — no DATABASE_URL,
  no username, no port, no db name.
- Admin settings endpoint: booleans/names only (API keys, SMTP password, DB
  URL never exposed).

## New diagnostics surface (reviewed, minimal)

- `GET /api/admin/diagnostics` requires `platform.settings.manage`
  (Super-Admin permission). Ring stores: exception class, route template
  (ids collapsed), request id, message truncated to 200 chars with
  query-string stripping. No stack traces, no payloads, no auth headers.
  Bounded (50). Returns `[]` for non-admins via standard 403 path.

## Auth/roles

- Server-side RBAC (JWT + DB roles + permission rows); browser roles never
  trusted; OAuth (Google GIS/FedCM) profile provisioning keyed to the auth
  user id, idempotent; duplicate signup → 409 (verified on prod).
- RLS: dashboard schema 29/29 tables enabled (no weakening; force-flag
  nuance documented in the DB doc).

## Deployment exposure

- SSO protection `all_except_custom_domains`: previews/deployment URLs
  require Vercel login; the production domain is public (product). Public
  pages carry `noindex` for app shell/API docs (private_pages_noindex
  middleware). OpenAPI schema requires auth path — verified unreachable.

## Residual risks (honest)

- Prod Redis disabled → rate-limiting via in-process fallback only
  (single-instance behavior on serverless is per-instance).
- Prod DB project ref not documented anywhere in the repo (deliberate);
  owner should record it in their secrets manager. PR-009 decision pending.
- Super Admin consolidation pending (PR-010).
