# CI/CD Guide

Pipeline: `.github/workflows/ci.yml` — every stage below **actually runs and
has passed** on this repository's commits (see the run history).

## Stages

| Stage | Job | What it verifies |
|---|---|---|
| 1 | `lint` | checkout, pinned deps, `ruff check` (pyflakes + syntax) |
| 2 | `test` | full pytest suite (unit + API + security), engine smoke + dogfood SARIF |
| 3 | `security` | `pip-audit` advisory scan (non-gating, reviewed), **no committed state/secret files**, no hardcoded secret patterns in source |
| 4 | `jobs-e2e` | **real Redis service container** + live uvicorn + **real worker process**: queue → process → verify findings → retry/dead semantics |
| 5 | `frontend` | `node --check` every shipped JS file, jsdom app E2E (chat, tickets, labels, isolation), landing harness, console monitor |
| 6 | `docker` | image build, container run, its own HEALTHCHECK passing, non-root uid check, engine scan inside the container |
| 7 | `terraform` | `fmt -check` + `init -backend=false` + `validate` for dev/staging/production + both modules |
| 8 | `kubernetes` | `kubeconform -strict` over every manifest |
| 9 | `deploy-checks` | serverless entrypoint present, infrastructure status document present + classified |

Type checking: the codebase is typed-where-it-matters (mypy is PLANNED — see
INFRASTRUCTURE.md); the lint job gates on real error classes (F/E9) rather
than style churn.

## Environments

* **Pull request** → all jobs + a Vercel **preview deployment** (GitHub integration).
* **main** → same jobs post-merge → Vercel **production** deploy → the
  live check (`/api/health` version + landing copy) is performed from the
  session via `fetch_page` and recorded in the round report.
* **Staging** is PLANNED (Vercel branch project + `deploy/terraform/environments/staging`).
* No untested change reaches production: merging requires green CI (branch
  protection) and the production deploy is the Git-integration of a verified
  commit only.

## Deployment & rollback runbook

1. **Deploy** = merge to main (GitHub → Vercel integration). Verify immediately:
   `GET /api/health` (expect the released `version`), landing page copy, and one
   authenticated flow from the round harness.
2. **Rollback app** = Vercel → Deployments → previous production deployment →
   *Promote to Production* (or `vercel rollback`). No schema action needed —
   migrations are additive; a previous app version ignores unknown columns.
3. **Rollback worker** = redeploy the previous image tag
   (`docker build` of the previous commit / previous K8s image tag). Jobs in
   flight are recovered by the worker's reconcile pass (see REDIS_ARCHITECTURE.md).
4. **Database migration safety** — schema changes are additive only
   (`_ensure_schema`); never rename/drop in the same release that stops using
   the old shape; every migration is exercised by the full test suite before
   merge.

## Failure triage

* Red `test` → run the failing test locally; almost always reproduced by
  `python -m pytest tests/<file> -q`.
* Red `jobs-e2e` → check the worker log step (printed on failure) and the
  redis service health; a timeout usually means the worker image/command broke.
* Red `docker` → the build log shows the failing stage; the healthcheck step
  shows app boot errors (`docker logs` step prints them).
* Red `terraform`/`kubernetes` → validation output names the file and line.
