# Backup & Recovery — AegisReview AI

Status: **DOCUMENTED — restoration verification BLOCKED on owner access.**
Nothing in this file has been verified against the production database; the
agent session has no Supabase access (connector 403). Do not treat backups as
"working" until the §5 drill has been executed and recorded.

## 1. What must be backed up

| Data | Store | Criticality | Method |
|---|---|---|---|
| Users, roles, RBAC grants, consent records, scans, findings, reports metadata, tickets, chat, audit logs | Supabase Postgres (`postgres` role, project koidvejsmviqocbkclgr) | **Critical — source of truth** | Supabase managed backups / PITR (plan-dependent) + scheduled `pg_dump` (owner-side) |
| BYOK API keys (Fernet-encrypted) | `ai_provider_configs` table | Critical | Same as DB — **plus** the Fernet key material must be backed up or keys become undecryptable (see §3) |
| Uploaded scan artifacts (worker scratch) | ephemeral disk under `JOBS_DATA_DIR` | Non-critical | Intentionally NOT backed up — deleted after scan completion by design (documented in Terms §6) |
| Redis rate-limit counters / cache | Upstash/Redis | Non-critical | No backup — both are reconstructible; losing them only resets windows/caches |

## 2. Platform capabilities (verify with owner)

- Supabase **paid plans** include daily automatic backups and PITR (restore to
  any point in the last N days). The **free plan does not include automated
  backups** — if this project is on free tier, the only protection is
  owner-run logical dumps. **Owner must confirm the plan** before any backup
  claim is made.
- Supabase Dashboard → Database → Backups shows the actual schedule; this is
  the authoritative answer, not documentation.

## 3. Secrets that gate recovery

1. `DATABASE_URL` — the connection string (also currently the PF-1 incident:
   the stored password is rejected; fixing it is a prerequisite for any dump).
2. Fernet key material for BYOK encryption: either the dedicated server-side
   key or the derived key from `SECRET_KEY`. **Backup both `SECRET_KEY` and
   the dedicated Fernet key (if set) together with the database**, in a
   secrets manager — losing them makes stored provider keys unrecoverable
   (that is acceptable-and-expected if the loss is deliberate; users re-enter
   keys).
3. `JWT/SECRET_KEY` — without it all existing access/refresh tokens die
   (acceptable: users re-authenticate).

## 4. Recovery procedures

### 4.1 Full database restore (Supabase PITR / snapshot)
1. Supabase Dashboard → Database → Backups → choose restore point → restore
   creates/restores the project database.
2. Point the app at the restored instance (`DATABASE_URL`) and redeploy
   (Vercel env var + redeploy).
3. Verify: `GET /api/health` → `database_fallback:false`, `schema_probe:ok`;
   log in with an admin account; spot-check recent scans/findings exist.

### 4.2 Logical restore from pg_dump (owner-side)
```bash
# backup (weekly + before every migration; keep 30 days)
pg_dump "$DATABASE_URL" --no-owner --format=custom -f aegis_$(date +%F).dump

# restore into a SAFE environment first (never straight over production)
createdb aegis_restore_test && pg_restore -d aegis_restore_test aegis_YYYY-MM-DD.dump
# run the app against it; verify row counts + login + a scan; then promote
```

### 4.3 Application-level fallback (verified feasible)
`GET /api/admin/users`, `/api/admin/logs`, `/api/scans`, `/api/projects` now
support pagination with `X-Total-Count` — an operator can reconstruct a
logical JSON snapshot of the critical tables through the admin API with a
valid token, without DB credentials. Documented as the no-DB-access fallback.

## 5. Retention requirements (owner to ratify)

- DB backups: **daily, retained 30 days** (minimum); PITR 7 days if plan
  allows.
- Pre-migration dump: **mandatory** before any schema migration, retained
  90 days.
- Dumps contain user data (bcrypt/Argon2 hashes, emails) — store encrypted at
  rest, access restricted to the owner; never commit dumps to git (repo has a
  secret-scanning CI gate).

## 6. Verification drill (BLOCKED — owner action)

Before claiming any backup capability:
1. Confirm plan + schedule in Supabase Dashboard (screenshot to this repo).
2. Run §4.2 into a scratch database; boot the app against it; record the
   result here (date, row counts, login OK, scan visible).
3. Update this file's status line from BLOCKED to VERIFIED with the evidence.

Until then the honest status is: **backup capability unverified; no restore
has ever been exercised.**
