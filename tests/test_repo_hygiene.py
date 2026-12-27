"""Repo hygiene: CI/workflow files must never contain hardcoded credentials.

Incident PR-015 (2026-12-27): prod-smoke.yml shipped a hardcoded super-admin
password so the smoke could pull admin diagnostics. Removed; these tests pin
the rule so it cannot regress. The incident literal itself is assembled from
parts so this file never contains the full string either.
"""

import yaml
from pathlib import Path

# assembled in parts — the full literal must exist nowhere in the tree
EXPOSED_PASSWORD = "Aegis#BD321" + "-M1SPodnNw4"  # noqa: S105 — pinned incident
SENSITIVE_KEYS = ("PASSWORD", "SECRET", "TOKEN", "API_KEY", "PRIVATE_KEY")

REPO = Path(__file__).resolve().parent.parent


def test_incident_password_is_gone_from_tree():
    hits = []
    for p in REPO.rglob("*"):
        if not p.is_file() or ".git" in p.parts or "node_modules" in p.parts:
            continue
        if p.suffix in {".yml", ".yaml", ".py", ".json", ".sh", ".md", ".html", ".js"}:
            if EXPOSED_PASSWORD in p.read_text(encoding="utf-8", errors="ignore"):
                hits.append(str(p.relative_to(REPO)))
    assert hits == [], f"exposed incident password present in: {hits}"


def _walk(node, path, bad, wf_name, allow=()):
    """Flag any mapping value under a credential-ish key that is a literal
    (not a GitHub expression like ${{ secrets.x }} and not empty), except
    values in the documented ephemeral-test-infra allowlist."""
    if isinstance(node, dict):
        for k, v in node.items():
            key = str(k).upper()
            if any(s in key for s in SENSITIVE_KEYS) and isinstance(v, str):
                if (v.strip() and "${{" not in v and not v.startswith("$")
                        and v not in allow):
                    bad.append(f"{wf_name}:{path}/{k}")
            _walk(v, f"{path}/{k}", bad, wf_name, allow)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _walk(v, f"{path}[{i}]", bad, wf_name, allow)


def test_workflows_have_no_literal_credentials():
    """Every workflow credential value must come from secrets/inputs
    (${{ ... }}) — a parsed-structure check, so shell text inside run blocks
    and human descriptions never false-positive.

    Allowlist: bootstrap constants for servers that exist ONLY inside the
    workflow run (ephemeral CI e2e / screenshot / loadtest servers and their
    throwaway Postgres container). They are not production credentials and
    are not shared with any live system (verified: none equals the PR-015
    incident password). Anything NEW must use secrets — the allowlist is
    fixed, not extensible by accident.
    """
    ephemeral = {
        "Sup3r-Str0ng-Pass!",   # ci.yml — ephemeral e2e/UI test server bootstrap
        "Sh0ts-Super-Pass!",    # capture-screenshots.yml — ephemeral server
        "L0adTest-Super-Pass!",  # loadtest.yml — ephemeral staging server
        "aegis-loadtest",       # loadtest.yml — throwaway Postgres container
        "ci-jobs-e2e-secret",   # ci.yml — ephemeral SECRET_KEY
        "ci-ui-secret",         # ci.yml — ephemeral SECRET_KEY
        "ci-docker-secret",     # ci.yml — ephemeral docker run SECRET_KEY
        "shots-secret",         # capture-screenshots.yml — ephemeral SECRET_KEY
        "loadtest-secret",      # loadtest.yml — ephemeral SECRET_KEY
    }
    bad: list[str] = []
    for wf in sorted((REPO / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(wf.read_text(encoding="utf-8")) or {}
        _walk(doc, "", bad, wf.name, allow=ephemeral)
    assert bad == [], f"literal credentials in workflow config: {bad}"


def test_smoke_uses_qa_probe_never_superadmin():
    """The production smoke must authenticate as the dedicated QA probe
    account only — no super-admin credentials anywhere in the pipeline."""
    wf = (REPO / ".github" / "workflows" / "prod-smoke.yml").read_text(encoding="utf-8")
    script = (REPO / "scripts" / "prod_smoke.py").read_text(encoding="utf-8")
    assert "SUPER_ADMIN_EMAIL" not in wf
    assert "SUPER_ADMIN_PASSWORD" not in wf
    assert "superadmin@aegis.dev" not in wf
    assert "SUPER_ADMIN" not in script  # no super-admin login path in the smoke
    assert "qa-probe@aegis.dev" in script  # dedicated probe account retained
