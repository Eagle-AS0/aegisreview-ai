"""Dependency-manifest hygiene checks (heuristic, inventory-level).

Parses ``requirements.txt`` and ``package.json`` in a scanned tree and flags
unpinned or open-ended version specifiers, which make builds non-reproducible
and silently pull in unreviewed upstream changes.

This is deliberately NOT a CVE scan: no live vulnerability database is
consulted, so results describe reproducibility/supply-chain hygiene only.
Pin exact versions and commit a lockfile in production.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .models import Finding

MAX_MANIFEST_BYTES = 256_000
MAX_FINDINGS_PER_MANIFEST = 100
_SKIP_DIRS = {"node_modules", ".venv", "venv", "__pycache__", ".git"}

_REQ_NAME = re.compile(r"^([A-Za-z0-9._-]+)(\[[^\]]*\])?\s*(.*)$")

_CWE = "CWE-1104"  # Use of Unmaintained Third-Party Components
_OWASP = "OWASP A06:2021 — Vulnerable and Outdated Components"


def _fingerprint(rule_id: str, file: str, line: int, pkg: str) -> str:
    raw = f"{rule_id}|{file}|{line}|{pkg}".lower()
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _make(
    rule_id: str,
    title: str,
    file: str,
    line: int,
    pkg: str,
    spec_display: str,
    language: str,
    why: str,
    fix_hint: str,
    fix_example: str,
) -> Finding:
    return Finding(
        rule_id=rule_id,
        title=title,
        severity="low",
        confidence="medium",
        cwe=_CWE,
        owasp=_OWASP,
        file=file,
        line=line,
        column=1,
        code=spec_display,
        message=f"Dependency `{pkg}` is declared as `{spec_display}`.",
        why=why,
        fix_hint=fix_hint,
        vuln_example=spec_display,
        fix_example=fix_example,
        language=language,
        tags=["dependencies", "supply-chain"],
        fingerprint=_fingerprint(rule_id, file, line, pkg),
    )


def _classify(spec: str) -> str | None:
    """Return a rule id for a floating/open-ended spec, else None (pinned)."""
    s = spec.strip()
    if s == "":
        return "AEGIS-DEPS-001"
    if s.startswith(("==", "~=", "===")):
        return None
    if s.startswith((">=", ">")) or "*" in s:
        return "AEGIS-DEPS-002"
    # upper-bound-only or compound specs with a pin are acceptable here
    return None


def _requirements_findings(path: Path, rel: str) -> list[Finding]:
    out: list[Finding] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for lineno, raw in enumerate(lines, 1):
        line = raw.split("#", 1)[0].strip() if not raw.lstrip().startswith(("http", "git+", "-e")) else ""
        if not line or line.startswith(("-", "http", "git+", "file:")):
            continue
        line = line.split(";", 1)[0].strip()  # drop environment markers
        m = _REQ_NAME.match(line)
        if not m:
            continue
        pkg, spec = m.group(1), (m.group(3) or "").strip()
        rule_id = _classify(spec)
        if rule_id is None:
            continue
        display = line.split("#", 1)[0].strip()
        if rule_id == "AEGIS-DEPS-001":
            title = "Unpinned dependency"
            why = (
                f"`{pkg}` declares no version at all, so every install may resolve a "
                "different release than the one that was reviewed. A compromised or "
                "broken upstream release would be picked up silently."
            )
            fix_hint = f"Pin `{pkg}` to an exact version (`{pkg}==x.y.z`) and commit requirements with hashes/lockfiles."
            fix_example = f"{pkg}==1.0.0"
        else:
            title = "Open-ended dependency version range"
            why = (
                f"`{pkg}` uses an open-ended range (`{spec}`) with no upper bound, so "
                "future major releases — including breaking or malicious ones — are "
                "accepted without review."
            )
            fix_hint = f"Bound `{pkg}` above (for example `>=1.0,<2`) or pin an exact, reviewed version."
            fix_example = f"{pkg}==1.0.0"
        out.append(_make(rule_id, title, rel, lineno, pkg, display, "python", why, fix_hint, fix_example))
        if len(out) >= MAX_FINDINGS_PER_MANIFEST:
            break
    return out


def _package_findings(path: Path, rel: str) -> list[Finding]:
    out: list[Finding] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        data = json.loads(text)
    except (OSError, ValueError):
        return out
    if not isinstance(data, dict):
        return out
    lines = text.splitlines()

    def line_of(pkg: str) -> int:
        needle = f'"{pkg}"'
        for i, ln in enumerate(lines, 1):
            if needle in ln:
                return i
        return 1

    for section in ("dependencies", "devDependencies"):
        deps = data.get(section)
        if not isinstance(deps, dict):
            continue
        for pkg in sorted(deps):
            spec = deps[pkg]
            if not isinstance(spec, str):
                continue
            s = spec.strip()
            if s.startswith(("http", "git+", "file:", "link:")):
                continue  # URL/alias deps cannot be judged as ranges here
            if s in ("*", "latest"):
                rule_id = "AEGIS-DEPS-002"
                title = "Floating dependency version"
                why = (
                    f"`{pkg}` is declared as `{s}`, so installs always float to the "
                    "latest publish — unreviewed upstream changes (including typosquats "
                    "and account takeovers) land without any signal."
                )
                fix_hint = "Pin an exact reviewed version and commit a lockfile (package-lock.json / yarn.lock)."
                fix_example = f'"{pkg}": "1.0.0"'
            elif s == "":
                rule_id = "AEGIS-DEPS-001"
                title = "Unpinned dependency"
                why = f"`{pkg}` declares no version, so installs are non-reproducible."
                fix_hint = "Pin an exact reviewed version and commit a lockfile."
                fix_example = f'"{pkg}": "1.0.0"'
            elif s.startswith((">=", ">")) or "*" in s:
                rule_id = "AEGIS-DEPS-002"
                title = "Open-ended dependency version range"
                why = (
                    f"`{pkg}` uses an open-ended range (`{s}`) with no upper bound, so "
                    "future major releases are accepted without review."
                )
                fix_hint = "Bound the range above or pin an exact, reviewed version."
                fix_example = f'"{pkg}": "1.0.0"'
            else:
                continue  # exact, ^, ~ ranges are treated as pinned
            out.append(
                _make(rule_id, title, rel, line_of(pkg), pkg, f"{pkg}@{s or '(no version)'}",
                      "javascript", why, fix_hint, fix_example)
            )
            if len(out) >= MAX_FINDINGS_PER_MANIFEST:
                return out
    return out


def dependency_findings(root: str | Path) -> list[Finding]:
    """Inventory findings for requirements.txt / package.json under ``root``."""
    root = Path(root)
    findings: list[Finding] = []
    if not root.is_dir():
        return findings
    parsers = (
        ("requirements.txt", _requirements_findings),
        ("package.json", _package_findings),
    )
    for name, parser in parsers:
        for manifest in sorted(root.rglob(name)):
            if any(part in _SKIP_DIRS for part in manifest.parts):
                continue
            try:
                if manifest.stat().st_size > MAX_MANIFEST_BYTES:
                    continue
                rel = str(manifest.relative_to(root))
            except (OSError, ValueError):
                continue
            findings.extend(parser(manifest, rel))
    return findings
