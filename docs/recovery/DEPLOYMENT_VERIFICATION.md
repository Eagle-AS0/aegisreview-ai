# Deployment Verification — Phase 12 (2026-12-26)

## Pipeline (verified end-to-end)

- Every merge to `main` auto-deploys (Git integration). 78 production
  deployments on record; recent ones READY in ~60–120 s
  (`results/vercel_diagnosis.txt`, runs 51988242255 / 51988567238 /
  51988836736).
- Single Vercel project `prj_hyzqJTk0PY70GyWrPKlAJfsZSLC1` — visible from
  both the personal and the team scope (`team_bMglxcZPeMGgGY9gGtUKGjO7`);
  the earlier "two same-name projects" hypothesis was a resolution artifact
  of listing the same project through two scopes. Domain
  `aegisreview-ai.vercel.app` is bound to this project.
- `vercel.json`: function `api/index.py` maxDuration 300 s; includes static/
  pages/samples; static cache 1 h + SWR (PR-005).

## Incident PR-001 — production served stale code (RESOLVED)

- **Symptom:** deploy run 51986724984 READY + health ok, but the public
  domain still served a pre-#52 bundle (`/api/findings` 404; scan/report
  500s).
- **Diagnosis chain (all evidence committed):** runs 51987749927 →
  51987924716 → 51988242255 → 51988567238 → 51988836736
  (`.github/workflows/diagnose-vercel.yml`, report:
  `results/vercel_diagnosis.txt`). Decisive finding: the newest production
  deployment's alias list contained only
  `aegisreview-ai-amansaiyeddev-3325.vercel.app` and
  `aegisreview-ai-git-main-…` — **not** the public domain. Project setting
  `ssoProtection: all_except_custom_domains` stops Vercel from auto-aliasing
  the default production domain, leaving it pinned to an old deployment.
- **Repair:** `.github/workflows/repair-domain.yml` (run 51989214864):
  remove + re-add the domain → re-bound to newest production deployment;
  polled public health until new-build fields appeared
  (`results/domain_repair.txt`).
- **Verification:** prod smoke run 51990442516 — all 10 steps PASS against
  the public domain (snippet/ZIP/report/findings 200 with real rows).

## Standing deploy-verification protocol (anti "green ≠ live")

1. Never trust READY alone: check `GET /api/health` on the **public domain**
   for build-identifying fields (`version`, `database_host_domain`,
   `schema_probe` — uncached).
2. Run the prod smoke (`prod-smoke.yml`, commit_to_branch) — it writes
   `results/prod_smoke.json` and fails the job only after committing evidence.
3. Deployment URLs are SSO-walled (PR-004) — verify via the public domain,
   not per-deployment URLs.

## Deploy-related workflows (all committed to the repo)

- `prod-smoke.yml` — 10-step live journey + evidence commit + evaluate-only
  gate.
- `diagnose-vercel.yml` — read-only mapping (projects, domains, deployments
  with commit SHAs + alias state).
- `repair-domain.yml` — domain re-bind + health verification + SSO fallback.
