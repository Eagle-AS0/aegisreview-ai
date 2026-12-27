# Row Level Security — AegisReview AI

**Status:** implemented on every table (migration `aegis_rls`), verified live
against the production Supabase PostgreSQL (probes 8–10, see
`DATABASE_TEST_REPORT.md`).

> **2026-12-27 re-verification:** a Security Advisor lint-0013 finding
> against `public.projects` prompted a live re-check: all 29 public
> tables already had RLS enabled (migration `aegis_rls`) and the REST
> roles held no DML grants, so the finding did not reflect this
> database's state (stale advisor cache or a different database).
> Migration `20261227080558` now enables RLS dynamically on every public
> table, revokes all REST-role table privileges (including the residual
> `REFERENCES`/`TRIGGER`/`TRUNCATE` grants), and revokes defaults for
> future tables; `init_db()` enforces the same at startup on PostgreSQL
> (tables created by `create_all` on a fresh database included). The
> advisor's residual `rls_enabled_no_policy` INFO is expected —
> deny-by-default is the design. `FORCE ROW LEVEL SECURITY` remains
> deliberately off: the backend connects as `postgres` (`BYPASSRLS`)
> and is the authorization layer.

---

## 1. The three enforcement layers (defense in depth)

```
Browser ──(only /api/* over HTTPS)──> FastAPI backend ──(owner DB role)──> PostgreSQL
   │                                       │
   │  L1: never talks to PostgREST,        │  L2: RLS enabled on ALL tables,
   │  never holds any DB/service key;      │      ZERO policies for anon/authenticated
   │  roles/permissions asserted only      │      → REST surface returns nothing
   │  by the server from users.role        │
   │                                       │  L3: Storage buckets private,
   │                                       │      owner-scoped policies only
```

### Layer 1 — server-side authorization (the enforcing layer)
Every request is authorized in `aegis/security.py` from the caller's
database-stored role (`users.role`). The browser never asserts a role or
permission; roles are granted exclusively server-side (§16-E / §17-C: OAuth
accounts are always `user`, Developer only via Super-Admin approval of
`developer_requests`, Super Admin is the only Super Admin). The full matrix is
tested by `tests/test_rbac_matrix.py` and `tests/test_super_admin_rbac.py`.

### Layer 2 — PostgreSQL RLS as a hard wall (this migration)
`ENABLE ROW LEVEL SECURITY` is applied to **all 28 application tables plus the
legacy `admins` table**, and **no policy is granted to the `anon` or
`authenticated` REST roles**. PostgreSQL RLS is deny-by-default, so any access
attempt through the Supabase REST/GraphQL surface returns **zero rows / 42501
permission denied** — strictly tighter than the application access matrix:
users, developers, support and admins get *nothing* through that surface,
because the product never uses it.

### Layer 3 — Storage
Four private buckets with owner-scoped policies only (see
`STORAGE_ARCHITECTURE.md`). No public bucket exists.

## 2. Why deny-everything for REST roles is the correct posture here

The application connects as the table **owner** (the Vercel↔Supabase
integration's `postgres` role), which bypasses RLS — by design, because the
backend *is* the authorization layer and must not be blocked by policies that
cannot see the application's JWTs. The alternatives were rejected deliberately:

- **Per-user policies keyed on Supabase Auth JWTs** — the app does not use
  Supabase Auth (`auth.users` is empty; the app has its own JWT + bcrypt
  auth). Policies reading `auth.jwt()` would be dead code that *looks* like
  enforcement. The two dormant users policies from the earlier hand-built
  round are kept and documented as such; they activate automatically only if
  Supabase Auth is ever adopted.
- **`FORCE ROW LEVEL SECURITY` + a GUC carrying the app's user id** — this
  would make RLS apply to the owner and genuinely per-user-filter the app's
  own queries. It is the strongest possible setup, but it makes every query
  path fail closed if one session forgets to set the GUC, and the payoff over
  Layer 1 (which is the *only* path that can reach the data) is marginal. It
  is documented here as the hardening step to take **if** direct-to-Postgres
  clients are ever introduced.

> **"Never disable RLS just to make an application feature work"** — RLS is
> enabled everywhere and never disabled; the application works because the
> owner role bypasses RLS, not because RLS was weakened.

## 3. Access-matrix mapping (product rule → where it is enforced)

| Product rule (§17 brief) | Server-side enforcement (Layer 1) | DB-level (Layer 2) | Regression tests |
|---|---|---|---|
| Users access only their authorized projects | `accessible_project` / `owned_project` deps in `aegis/api/app.py` | REST roles: deny-all | `tests/test_api.py`, `test_rbac_matrix.py`; live probe: probe 9 |
| Users see only their own scan results | scans filtered by `owner_id` / accessible project | REST roles: deny-all | `tests/test_api.py` |
| Developers access only assigned projects | assignment check on `projects.assigned_to_id`; no assignment → 404 | REST roles: deny-all | `tests/test_human_review.py`, `test_rbac_matrix.py` |
| Developers communicate only in authorized conversations | project chat = owner + assigned dev + admins; review chat = requester + assigned dev + staff | REST roles: deny-all | `tests/test_human_review.py` |
| Support sees only authorized support records | `tickets.manage` scoped to routed/assigned tickets; sanitized diagnostics only; never source code | REST roles: deny-all | `tests/test_rbac_matrix.py`, `test_byok_ai_provider.py` |
| Only Super Admin manages privileged settings & roles | `require_permission` / `admin_permission` deps; `users.create` & role grant/reject are Super-Admin-only | REST roles: deny-all | `tests/test_super_admin_rbac.py` |
| Users cannot promote themselves | role changes exist only on Super-Admin admin endpoints; no self-serve role route exists | native PG enum `userrole` + REST deny | `tests/test_super_admin_rbac.py` |
| Users cannot modify their own permissions | profile/self-service endpoints never accept role/permission fields | REST roles: deny-all | `tests/test_rbac_matrix.py` |
| Password hashes / AI keys / API key secrets are never exposed | serializers never include them; BYOK keys decrypted only for the owning user | columns are not even reachable via REST | `tests/test_api.py`, `test_byok_ai_provider.py`, live grep (F8 in the audit) |

## 4. Policy inventory

| Table | Policies for `anon` | Policies for `authenticated` | Effective REST access |
|---|---|---|---|
| `users` | none | `users_select_own` (JWT email match)¹ · `users_select_admin` (via `aegis_is_admin()`)¹ | own-row read only when a Supabase Auth JWT exists — dormant |
| `role_permissions`, `platform_settings` | none | admin-tier read¹ | dormant admin read |
| all other 25 app tables | none | **none** | **deny (zero rows / 42501)** |
| `admins` (legacy) | none | none | deny |
| `storage.objects` (4 aegis buckets) | none | `aegis_<bucket>_owner` — own top-level folder only | owner-scoped CRUD for authenticated users |

¹ Dormant: requires a Supabase Auth JWT, which the app never issues.

## 5. Credential handling rules (verified)

- **No Supabase service-role key in frontend code** — grep over
  `aegis/static/**` finds zero references to Supabase, `supabaseKey`,
  `service_role`, or any key material. The frontend is pure HTML/JS talking to
  `/api/*` only. (`tests/test_super_admin_rbac.py` also asserts no
  `service_role`/`postgres://` literals leak into user-visible payloads.)
- **Secrets live server-side only**: OAuth client secrets, SMTP credentials,
  `USER_KEY_ENCRYPTION_KEY`, DB credentials — all environment variables read
  in `aegis/config.py`, never returned by any endpoint.
- **Never plaintext at rest**: bcrypt password hashes, Fernet BYOK keys,
  SHA-256 API keys and reset tokens (audit F8).

## 6. Operational notes

- Adding a future *direct* Supabase client (e.g., realtime subscriptions)
  requires writing explicit policies per table first — the deny-by-default
  wall makes that a conscious, reviewed act rather than an accident.
- The `CREATE` privilege was revoked from `anon`/`authenticated` on schema
  `public` (migration `aegis_rls`) so REST roles cannot create objects.
- `aegis_is_admin()` is `SECURITY DEFINER` with a pinned `search_path`
  (`public, pg_temp`) — safe against search-path hijacking.
