# Database Test Report — AegisReview AI

**Environment:** production Supabase PostgreSQL (project `ikmopfgsmifnsycpbtfe`,
PostgreSQL 17) for the live probes; local SQLite engines for the pytest suite.
**Date:** 2026-12-25. **Every probe and test below actually executed** — nothing
in this report is projected.

---

## 1. Live PostgreSQL probes (13 probes, all PASS)

Executed via the Supabase SQL interface against the real database. Probe rows
were created, verified, and then removed (cleanup verified: 0 probe rows
remaining; probe cleanup returned 0 remaining).

| # | Rule under test | Method | Expected | Result |
|---|---|---|---|---|
| 1 | FK integrity: scans cannot reference a missing project | INSERT scan with nonexistent `project_id` | FK violation | ✅ `23503` |
| 2 | CHECK constraint: severity domain | INSERT finding with invalid `severity` | CHECK violation | ✅ `23514` |
| 3 | UNIQUE: no duplicate account email | INSERT `users` with duplicate email | unique violation | ✅ `23505` |
| 4 | Native PG enum: `userrole` domain | INSERT `users` with invalid role label | invalid enum label | ✅ `22P02` |
| 5 | NOT NULL: required fields cannot be omitted | INSERT with missing `NOT NULL` column | null violation | ✅ `23502` |
| 6a | ON DELETE CASCADE, users level: deleting a user removes their scan tree | delete user with project → scan → finding | children gone | ✅ counts 0 after delete |
| 6b | ON DELETE CASCADE, project/scan level | delete project with scan/finding | children gone | ✅ counts 0 after delete |
| 7 | ON DELETE SET NULL: attribution anonymized, history kept | delete the assigned developer & the reviewer | rows kept, FK cols NULL | ✅ project kept, `assigned_to_id NULL`; `developer_requests` kept, `reviewed_by_id NULL` |
| 8 | RLS: anonymous REST reads denied | `SELECT` as `anon` on a table | permission denied / zero rows | ✅ `42501` |
| 9 | RLS: authenticated REST reads denied (deny-by-default wall) | `SELECT` as `authenticated` | permission denied / zero rows | ✅ `42501` |
| 10 | RLS: authenticated REST writes denied | `INSERT` into `platform_settings` as `authenticated` | permission denied | ✅ `42501` |
| 11 | Privacy-by-design: no source code retained after a scan | inspected `project_files` handling + schema | no blob columns; payloads transient | ✅ metadata-only columns |
| 12 | Storage private-by-default | inspect `storage.buckets` + policies | all 4 buckets private, owner-scoped policies only | ✅ public=false ×4, anon has no policy |
| 13 | Idempotent init: fresh-DB bootstrap is repeatable | ran the app's `init_db()` path twice on a scratch DB | no errors, no duplicate objects | ✅ |

Probes 6–7 double as the **retention/deletion-semantics** test required by the
brief: ownership data is fully removed (cascade), attribution is preserved
(SET NULL) — verified at the database level, not just by ORM declaration
(`tests/test_database.py` asserts the same semantics through SQLAlchemy
`ondelete=` on every FK).

## 2. Storage policy checks

- `storage.buckets`: exactly the 4 intended buckets, all `public=false`,
  with the configured `file_size_limit` and `allowed_mime_types` matching
  migration `aegis_storage`.
- `pg_policies` on `storage.objects`: exactly 4 `aegis_*` policies, all
  `FOR ALL TO authenticated`, both `USING` and `WITH CHECK` keyed on
  `(storage.foldername(name))[1] = auth.uid()::text`; zero `anon` policies.
  **Correction (2026-12-27):** that probe did not print the `bucket_id`
  predicate, missing that migration `aegis_storage` had generated
  `bucket_id = '<policy name>'` (a `format()` `%1$s` bug) — the policies
  never matched any bucket. Fixed by migration `20261227080227` and
  re-verified with the full `qual`/`with_check` expressions; future probes
  must print the whole predicate, not fragments.

## 3. pytest suite (451 passed, 0 failed)

Full run: `451 passed` — 428 pre-existing (auth, RBAC matrix, human review,
BYOK, API, admin, static, etc.) plus the 23 new database tests
(`tests/test_database.py`) below. All 23 new tests run on their own SQLite
engine per test with `PRAGMA foreign_keys=ON` so FK/cascade semantics are
actually exercised, not merely declared.

| Test | What it proves |
|---|---|
| FK/cascade & SET NULL group | user→project→scan→finding cascade chain deletes fully; developer/reviewer deletion sets `assigned_to_id`/`verified_by_id`/`reviewed_by_id`/`assigned_developer_id` NULL and keeps rows |
| Unique constraints group | duplicate email rejected; per-(review,finding) verification uniqueness; one AI provider config per user |
| NOT NULL / required group | required columns rejected when omitted |
| Enum-domain group | severity/status/role/verdict values pin the canonical domains (documented — SQLite cannot enforce PG enums; PG enforces natively, probe 4) |
| `init_db` idempotency | running bootstrap twice is safe (pairs with probe 13) |
| manifest ↔ models agreement | `scripts/schema_manifest.py` output matches `Base.metadata` — keeps the parity tooling honest |

## 4. Parity verification (schema correctness at the catalog level)

Catalog diff of live Supabase vs model-generated manifest, 2026-12-25
(method: the three queries in `DATABASE_MIGRATIONS.md` §5):

| Category | Compared | Mismatches |
|---|---|---|
| Columns (28 tables) | 284 | **0** |
| Foreign keys (incl. ON DELETE actions) | 47 | **0** |
| Unique constraints | 10 | **0** |
| Primary keys | 28 | **0** (after correcting a comparison artifact) |
| Indexes | 66 expected | **0 missing** (+7 documented intentional extras) |
| CHECK / enum domains | 8 CHECK + 2 PG enums | **0** (probes 2 & 4) |

Conclusion: a fresh install (models) and the live production database produce
identical structures; the "hand-built 4-table shadow schema" from the audit is
fully superseded (kept, repaired, RLS-walled — never dropped, per the
production-safety rules).

## 5. What was intentionally NOT tested (and why)

- **Vercel↔Supabase production cutover** — requires the owner's Vercel
  credentials (connector token is scope-limited; env access denied). The
  runbook is in `DATABASE_MIGRATIONS.md` §4; no claim of completion is made.
- **Supabase Auth flows** — the app uses its own JWT auth; `auth.users` is
  empty by design (audit F1/F4), so there is nothing to test there.
- **Branching / point-in-time recovery restore** — Supabase branching tools
  are not available on the current plan.
