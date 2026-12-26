# CI failure analysis — F841 lint failure (and full pipeline audit)

## Original error

GitHub Actions run [`51930711761`](https://github.com/Eagle-AS0/aegisreview-ai/actions/runs/51930711761)
(CI on `main`, job **"Lint & type errors"**, step **"Ruff (pyflakes + syntax errors)"**):

```
tests/ui/capture_screens.py:119:5: F841 Local variable `ok` is assigned to but never used
    |
119 |     ok, warned = 0, []
    |     ^^ F841
```

All other nine CI suites passed in the same run ("Background jobs — real
Redis + real worker", "Dependency & secret checks", "Terraform validate",
"Frontend checks (SPA in jsdom)", "Kubernetes manifests valid",
"Unit & API tests", "Docker build & container smoke", "Deployment
configuration checks" — success).

## Root cause

`tests/ui/capture_screens.py` counts successful captures in
`nonlocal_ok[0]` (a list used for closure mutation) but also declared a
redundant counter `ok, warned = 0, []` in the same refactor. `ok` was
written once and never read — a refactor leftover, exactly the class of
error Ruff's F841 exists to catch.

## Fix applied (no rule weakened, no suppression)

The unused assignment was removed — the actual success counter
(`nonlocal_ok[0]`, which gates `MIN_OK` and the script exit code) was the
intended logic and was kept:

```python
# before
ok, warned = 0, []
# after
warned = []
```

Files modified: `tests/ui/capture_screens.py` (one line; fixed in PR #48,
commit `1985301`). No Ruff configuration, no `# noqa`, no test was
disabled. (The identical pattern briefly recurred in the new
`scripts/perf/measure.py` during this change and was removed the same way
before pushing.)

## Tests executed

* `python -m ruff check .` locally → clean (before pushing).
* `pytest` → 470 passed at the time of the fix; 474 passed after this
  change's additions.
* Full CI re-run: **all 10 suites green** on `main` from run
  `51931820079` onward (`51932325406`, `51932695129`, `51932707610` —
  latest at time of writing).

## Full CI audit (brief §I checklist)

| Area | Status | Notes |
|---|---|---|
| Python version | ✅ | `setup-python@v7` pinned 3.11; all deps pinned in `requirements.txt` |
| Dependency installation | ✅ | single `pip install -r requirements.txt`; no missing deps observed across runs |
| Ruff linting | ✅ | clean after the F841 fix; enforced in "Lint & type errors" |
| Backend tests | ✅ | 474 passing (`tests/`) |
| Frontend tests | ✅ | jsdom harnesses run with `SEED_JSON` from `tests/ui/seed_ci.py` against a booted uvicorn — verified locally 23/23 + 23/23 + console-check ✅ |
| Playwright / browser | ✅ | no Playwright in the main CI suites by design (no browser download needed); screenshots use the runner's **preinstalled Chrome** via `channel="chrome"` in the separate `capture-screenshots.yml` workflow |
| Screenshot capture | ✅ | `capture-screenshots.yml`: boots seeded app → captures → optimizes PNGs → artifact + optional branch-commit; last runs 51931829856 / 51932333808 succeeded |
| Build processes | ✅ | Docker build + container smoke job green |
| Environment variables | ✅ | CI boots use ephemeral SQLite/Postgres/Redis URLs and throwaway credentials (never production secrets) |
| Workflow permissions | ✅ | `permissions: contents: read` for CI; `contents: write` only where the workflow intentionally commits back (screenshots/load-test) |

New workflow added in this change: `.github/workflows/loadtest.yml`
(workflow_dispatch; ephemeral Postgres+Redis service containers; k6 suite;
never touches production).

## Post-fix pipeline state

Latest CI runs on `main` and on pull requests: **success** (all 10 jobs).
The capture and load-test workflows are dispatch-only and succeeded on
their latest runs.
