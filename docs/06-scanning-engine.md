# 06 — How the security scanning system works

## Overview

Scanning is **deterministic**: the same input always produces the same
findings, score and report. No network calls, no LLM — the analysis is pure
Python in `aegis/engine/`. An AI review exists as an *optional, consent-based*
layer on top and is never required.

```
input (snippet | ZIP upload | git repository)
   │
   ▼
1. File discovery      ignore rules, size caps, test/doc handling
   │
   ▼
2. Language detection  per file (22 supported languages)
   │
   ▼
3. Rule matching       53 rules (regex/AST-style patterns, manifest checks)
   │
   ▼
4. Taint tracing       source → propagation → sink, with sanitizer awareness
   │                   (confidences: high / medium / low)
   ▼
5. Aggregation         per-severity counts, top risks, rule breakdown
   │
   ▼
6. Scoring             risk points = Σ severity weight × confidence factor
   │                   score = 100 − 26·log₁₀(1 + risk points)   (0–100)
   ▼
7. Grade & verdict     A+ ≥95 … F <40
                       critical → "Block release"
                       high     → "Fix before merge"
                       medium   → "Needs attention"
                       low/info → "Minor cleanup"
                       none     → "Clean"
```

## Inputs

| Entry point | What it does |
|---|---|
| `POST /api/scans/snippet` | Inline source + filename + language (fast, used by the dashboard's quick scan) |
| `POST /api/scans/upload` | ZIP file (≤ `MAX_UPLOAD_MB`, default 5 MB) — extracted, every file scanned |
| `POST /api/scans/repo` | Git URL — cloned with `dulwich` (pure Python, works on serverless) or the `git` binary; size cap `MAX_REPO_MB` |

Each run creates a `scans` row and one `findings` row per issue.

## Rules

- **53 rules** in `aegis/engine/rules.py` (`RULES` tuple), grouped by theme:
  injection/XSS/SQL, path traversal, command injection, deserialization,
  crypto misuse, hardcoded secrets, weak hashing, insecure config (debug
  mode, CORS, cookies), SSRF, XXE, open redirects, dependency/manifest issues,
  and more.
- Every rule carries an **id** (`AEGIS-…`), CWE references (43 CWEs covered),
  default severity, and confidence behaviour.
- Some rules are **manifest-only** (e.g. dependency pinning) or
  **test-relaxed** (findings in test files are down-weighted) — see
  `MANIFEST_ONLY_RULES` / `TEST_RELAXED_RULES`.
- Rules are exposed read-only via `GET /api/rules`.

## Taint traces

Findings are not bare line hits: the analyzer follows **source → sink**
flows (user input reaching a dangerous API) and records a **trace** — the
ordered chain of lines that justifies the finding. Sanitizers
(`aegis/engine/sanitizers.py`) cut the flow (e.g. proper escaping/parameterized
queries), which raises confidence when respected and avoids false positives.
Each finding stores: rule id, severity, confidence, title, message, file,
line, trace and CWE.

## Scoring, grades, verdicts

- **Risk points** — severity weight (`critical > high > medium > low > info`)
  multiplied by a confidence factor, summed over findings.
- **Score** — logarithmic damping (`100 − 26·log₁₀(1+pts)`): a few medium
  issues ≈ 74; a pile of criticals ≈ 15. No findings = 100.
- **Grade** — A+ ≥ 95, A ≥ 90, B ≥ 80, C ≥ 70, D ≥ 60, E ≥ 40, else F.
- **Verdict** — driven by the worst severity present (see pipeline above).

## CI gate

`POST /api/ci/gate` runs a scan and applies a **policy** (`engine/policy.py`):
budgets for critical/high/medium/low counts, a minimum score, an optional
maximum score drop versus a baseline, and a confidence filter
(`fail_on_confidence`, default high+medium).

- Policy passes → `200` (build may continue).
- Policy fails → `409` with machine-readable reasons (e.g. `"2 critical
  finding(s) exceed the budget of 0"`).

The dashboard ships a copy-paste CI example; the same endpoint works from any
pipeline that can POST JSON.

## AI review (optional)

- `POST /api/scans/{id}/ai-review` with `consent: true` sends the *finding
  summaries* (not whole repositories) to an OpenAI-compatible endpoint
  configured by `AI_ENABLED`, `AI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`.
- Without configuration the endpoint returns **`503` with an explicit
  message** — it never pretends to have run.
- Results land in `ai_recommendations` and are readable through
  `GET /api/scans/{id}/recommendations`.
- `GET /api/ai/status` reports the configuration honestly to the UI.

## Reports & exports

`POST /api/scans/{id}/reports` saves a report; `GET /api/scans/{id}/export`
streams it directly. Four formats, all generated locally:

| Format | Use |
|---|---|
| **HTML** | Human-readable, standalone — preview in the app with *View* and use **Print → Save as PDF** |
| **Markdown** | Paste into PRs, wikis, issues |
| **JSON** | Machine-readable, tooling |
| **SARIF** | Standard static-analysis interchange — upload to GitHub code scanning etc. |

Reports include score, grade, verdict, severity mix, rule breakdown and every
finding with its trace.

## Retention & privacy

Source code stays on the server only for the duration of a scan (temp dirs are
removed); what is persisted is the finding metadata (paths, lines, traces —
not full file contents). Deletion of a scan removes its findings and reports.
