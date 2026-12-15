"""AI recommendations (PDF module M10) via an OpenAI-compatible chat endpoint.

Design constraints — these are deliberate:

* **Disabled by default.** Without ``AI_ENABLED`` + ``AI_API_KEY`` the module
  raises :class:`AIUnavailable` and the API answers 503 with an actionable
  message. Deterministic results are never fabricated to look like AI output.
* **Explicit consent.** Callers must pass ``consent=True`` (the user clicked a
  confirmation); only then does scan-derived data leave the server.
* **Strict validation.** The provider must return the exact JSON shape we ask
  for; anything else is an :class:`AIError`, never a silent empty list.
* **No new dependencies.** Uses ``urllib`` from the standard library, matching
  the project's pinned requirements.
* **Outbound redaction.** Code snippets are masked before upload: secret-tagged
  findings never include their snippet, and credential-looking assignments are
  rewritten even in other findings.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import settings

SEVERITIES = {"critical", "high", "medium", "low", "info"}

# credential-shaped assignments are masked before anything leaves the server
_CRED_ASSIGN = re.compile(
    r"(?i)(\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token"
    r"|private[_-]?key|client[_-]?secret)\b\s*[:=]\s*)([\"']?)([^\s\"',;}\]]{4,})(\2)"
)


class AIUnavailable(RuntimeError):
    """AI analysis is not configured on this server (not an error in the request)."""


class AIError(RuntimeError):
    """The provider call failed or returned something we refuse to trust."""


def ai_status() -> dict[str, Any]:
    """Safe status for the UI — never leaks whether a key exists beyond a bool."""
    return {
        "enabled": settings.ai_configured,
        "model": settings.AI_MODEL if settings.ai_configured else None,
        "base_url": settings.AI_BASE_URL if settings.ai_configured else None,
        "consent_required": True,
    }


def _redact_snippet(finding: dict[str, Any]) -> str:
    code = str(finding.get("code") or "")[:400]
    tags = [str(t).lower() for t in (finding.get("tags") or [])]
    if any("secret" in t or "credential" in t for t in tags):
        return "[snippet withheld: credential finding]"
    return _CRED_ASSIGN.sub(r"\1\2[REDACTED]\4", code)


def build_payload(scan: dict[str, Any], findings: list[dict[str, Any]]) -> str:
    """Compact, redacted description of the scan for the provider."""
    lines = [
        f"Target: {scan.get('target', 'unknown')}",
        f"Score: {scan.get('score')}/100 (grade {scan.get('grade')})",
        f"Verdict: {scan.get('verdict', '')}",
        f"Severity counts: critical={scan.get('n_critical')} high={scan.get('n_high')} "
        f"medium={scan.get('n_medium')} low={scan.get('n_low')}",
        "",
        "Detected findings:",
    ]
    for i, f in enumerate(findings[: settings.AI_MAX_FINDINGS], 1):
        snippet = _redact_snippet(f)
        lines.append(
            f"{i}. [{f.get('severity', '?')}] {f.get('title', '')} — "
            f"{f.get('file', '')}:{f.get('line', 1)} ({f.get('rule_id', '')}, {f.get('cwe', '')})\n"
            f"   why: {str(f.get('why', ''))[:400]}\n"
            f"   code: {snippet}"
        )
    if len(findings) > settings.AI_MAX_FINDINGS:
        lines.append(f"... {len(findings) - settings.AI_MAX_FINDINGS} more findings omitted")
    # hard cap so a huge scan cannot produce an unbounded request
    return "\n".join(lines)[:60_000]


_SYSTEM_PROMPT = (
    "You are a senior application security engineer reviewing the output of a "
    "static analysis tool. Produce PRACTICAL, prioritised remediation guidance "
    "for the supplied findings. Return ONLY JSON in exactly this shape, with no "
    "markdown fences and no commentary:\n"
    '{"recommendations":[{"title":"...","message":"...","severity":'
    '"critical|high|medium|low|info","file":"...","line":1}]}\n'
    "Rules: 1..12 recommendations; severity must be one of the five listed; "
    "line must be a positive integer taken from the finding when applicable "
    "(use 0 if not file-specific); message must be 1..1500 characters of "
    "concrete advice (what to change and how); do not invent findings that are "
    "not in the input; do not include code secrets."
)


def review(scan: dict[str, Any], findings: list[dict[str, Any]], *, consent: bool) -> list[dict[str, Any]]:
    """Ask the configured provider for remediation recommendations.

    Raises AIUnavailable when not configured, AIError on transport/parse
    failures. Returns a validated list of recommendation dicts.
    """
    if not settings.ai_configured:
        raise AIUnavailable(
            "AI analysis is not configured on this server. "
            "Set AI_ENABLED=true, AI_API_KEY and (optionally) AI_BASE_URL/AI_MODEL."
        )
    if not consent:
        raise AIError("Explicit user consent is required before source-derived data is sent to the AI provider.")

    payload = build_payload(scan, findings)
    body = {
        "model": settings.AI_MODEL,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": payload},
        ],
    }
    req = Request(
        settings.AI_BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + settings.AI_API_KEY,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=settings.AI_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        raise AIError(f"AI provider rejected the request (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, OSError):
        raise AIError(
            f"The AI provider could not be reached within {settings.AI_TIMEOUT_SECONDS}s."
        ) from None

    try:
        envelope = json.loads(raw)
        content = envelope["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        raise AIError("AI provider returned an unexpected response shape.") from None
    if not isinstance(content, str):
        raise AIError("AI provider returned a non-text response.")

    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()

    try:
        decoded = json.loads(text)
        items = decoded["recommendations"]
        if not isinstance(items, list):
            raise TypeError("recommendations is not a list")
    except (json.JSONDecodeError, KeyError, TypeError):
        raise AIError("AI provider did not return valid JSON recommendations.") from None

    out: list[dict[str, Any]] = []
    for item in items[: settings.AI_MAX_FINDINGS]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:255]
        message = str(item.get("message") or "").strip()[:1500]
        severity = str(item.get("severity") or "info").lower()
        file = str(item.get("file") or "")[:512]
        try:
            line = max(0, int(item.get("line") or 0))
        except (TypeError, ValueError):
            line = 0
        if not title or not message:
            continue
        if severity not in SEVERITIES:
            severity = "info"
        out.append(
            {"title": title, "message": message, "severity": severity,
             "file": file, "line": line}
        )
    if not out:
        raise AIError("AI provider returned no usable recommendations.")
    return out
