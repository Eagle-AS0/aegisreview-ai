# Role Verification — Phase 12 (2026-12-26)

Roles: Super Admin, User, Developer, Support. Principles (verified in code
and tests): roles are **server-enforced** (JWT + DB role + permission rows);
browser-supplied role claims are never trusted; developer features require
approval; no cross-user project access; Support scope is tickets only (no
invented "PR" semantics).

## Matrix (evidence: `tests/test_rbac_matrix.py` (12 tests),
`tests/test_super_admin_rbac.py` (32 tests), `docs/ROLE_PERMISSION_MATRIX.md`)

| Capability | Super Admin | User | Developer | Support |
|------------|-------------|------|-----------|---------|
| Own projects/scans/reports CRUD | — | yes | yes (assigned) | no |
| Access other users' projects | no (isolation enforced) | no | assigned reviews only | no |
| Platform settings / toggles | yes (`platform.settings.manage`) | no | no | no |
| Admin diagnostics ring | yes | no | no | no |
| User management (role grants) | yes | no | no | no |
| Support tickets | all | own | own | assigned queue only |
| Review approval flow | grants approval | requests | receives approved assignments | — |

- **Cross-user isolation:** enforced by per-user query scoping + RLS on the
  dashboard Supabase schema (29/29 tables) — `tests/test_database.py` +
  connector-verified `relforcerowsecurity` review (see
  DATABASE_INTEGRITY_AND_RECONCILIATION.md).
- **Developer approval:** assignment requires an approved review record —
  negative tests in the RBAC matrix cover unapproved access denial.
- **Support:** ticket-scoped permissions only; no deployment/PR meaning is
  attributed to Support anywhere in the codebase (checked HEAD).
- **Super Admin bootstrap:** `ensure_admin_from_env()` provisions the env-
  configured account idempotently (`bootstrap_configured=false` in prod
  health — bootstrap not currently configured via env; the existing super
  admin works). Health exposes only booleans (`admin_exists`,
  `super_admin_exists`), never emails/keys.

## Open decision (PR-010)

The brief demands **exactly one** Super Admin. The dashboard Supabase DB
contains three legitimate accounts (two owner accounts + the
`superadmin@aegis.dev` bootstrap). Per the standing constraints (no deletion
or overwrite of prod users without explicit authorization and a verified
backup) **no account was modified**. Consolidation requires an owner
decision; the prod DB (a different Supabase project) has its own single
working super admin.
