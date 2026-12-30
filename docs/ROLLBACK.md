# Deployment Rollback — AegisReview AI

Scope: Vercel hosting (serverless API + static shell) with Supabase Postgres.
Principle: **rollback restores the previous application deployment only — it
never destroys or rewrites user data.**

## 1. Application rollback (Vercel)

1. **Instant rollback (preferred):** Vercel Dashboard → Deployments → pick the
   last known-good **production** deployment → `⋯` → **Promote to Production**
   (aliases the previous build immediately, zero build time). CLI equivalent:
   `vercel rollback <deployment-url>`.
2. **Redeploy an earlier commit:** Dashboard → Deployments → older entry →
   Redeploy (rebuilds; slower but exact-commit).
3. **Health gate after any rollback** (all must hold before declaring done):
   - `GET /api/health` → `status:ok`, `database_fallback:false` (if PF-1 was
     fixed), `schema_probe:ok`.
   - Sign in with a real account; open a scan; confirm a list endpoint
     returns `X-Total-Count`.
   - Check the deployment's function logs for 5xx spikes.

> Known production caveat (PF-7): a production deployment can sit "pending"
> on Vercel's side while PR previews succeed. Rollback is also the remedy —
> promote the last READY production deployment.

## 2. What rollback does NOT do (database)

- The app schema is created by SQLAlchemy `create_all` + additive versioned
  SQL migrations in `supabase/migrations/` (create-if-not-exists, indexes,
  RLS policies). **No destructive migrations exist** — an older build simply
  ignores columns/tables it doesn't know; newer tables are harmless to it.
- Therefore: **application rollback never needs a database rollback.** A
  rolled-back app keeps all user data created by the newer build.
- If a migration itself is faulty, the procedure is a **forward fix** (a new
  migration correcting it), never a destructive downgrade. If data damage has
  occurred, restore from backup per `docs/BACKUP_RECOVERY.md` §4 (owner
  action; requires the §5 verification drill to have been completed).

## 3. Rollback safety rules

1. Every schema change is additive (CREATE TABLE/INDEX IF NOT EXISTS, ADD
   COLUMN with defaults, RLS policies). No DROP/RENAME/ALTER-with-loss is
   accepted into the repo — enforced by review; CI runs migration application
   on a scratch database (Supabase Preview) where configured.
2. Never roll back by reverting the database.
3. Never "fix" production rows by hand without a verified backup (see the
   standing rule: no prod data changes without explicit authorization +
   backup).
4. After a rollback, re-run the e2e-prod workflow (Actions) to capture browser
   evidence of the restored build.

## 4. Automation boundaries

- Vercel performs the alias promotion; there is no self-hosted orchestrator to
  automate further. The health-gate checks above are simple `curl`/fetch
  assertions an owner (or the e2e workflow) runs post-promotion.
- The e2e-prod GitHub Actions workflow is the verification harness: it tests
  the **production domain** (health, landing, auth surface, 404, console/5xx
  gates) and publishes evidence artifacts — reuse it after any rollback.
