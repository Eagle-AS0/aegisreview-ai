"""AI-assisted security review (PDF module M10) — **bring your own key**.

Business model (deliberate, and enforced here)
------------------------------------------------
AegisReview AI does **not** sell AI API access and does **not** spend a
platform-owned provider key on a user's behalf. Every call to a model is made
with the **requesting user's own** provider API key, which they stored
encrypted in Settings -> AI Provider. Token usage and cost belong to the user's
own provider account.

Consequences implemented below:

* :func:`review` takes an explicit :class:`ProviderCredentials`. There is no
  module-level fallback to a server-owned key — if the caller has no key, the
  call fails with :class:`AIUnavailable` and the API answers 503 with an
  actionable message. Rule-based scanning is unaffected and keeps working.
* **AI output is a suggestion, never a confirmed vulnerability.** Every item
  returned is marked ``source="ai"`` and ``verified=False``; the UI labels it
  as an AI suggestion next to the deterministic scanner's verified findings.

Other design constraints, unchanged and still deliberate:

* **Explicit consent.** Callers must pass ``consent=True``; only then does
  scan-derived data leave the server.
* **Strict validation.** The provider must return the exact JSON shape we ask
  for; anything else is an :class:`AIError`, never a silent empty list.
* **No new dependencies.** Uses ``urllib`` from the standard library.
* **Outbound redaction.** Code snippets are masked before upload, and the
  caller's own API key can never appear in an error message or a log line.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from . import circuit
from .config import settings
from . import providers as provider_registry

log = logging.getLogger("aegis.ai")

SEVERITIES = {"critical", "high", "medium", "low", "info"}

# credential-shaped assignments are masked before anything leaves the server
_CRED_ASSIGN = re.compile(
    r"(?i)(\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token"
    r"|private[_-]?key|client[_-]?secret)\b\s*[:=]\s*)([\"']?)([^\s\"',;}\]]{4,})(\2)"
)


class AIUnavailable(RuntimeError):
    """The user has no usable AI provider configuration (not a server fault)."""


class AIError(RuntimeError):
    """The provider call failed or returned something we refuse to trust."""


@dataclass(frozen=True)
class ProviderCredentials:
    """The user's own provider settings, decrypted for a single call."""

    provider: str
    api_key: str
    model: str
    base_url: str

    def __repr__(self) -> str:  # pragma: no cover - defensive, keeps keys out of logs
        return (
            f"ProviderCredentials(provider={self.provider!r}, "
            f"model={self.model!r}, api_key='***')"
        )


def ai_status() -> dict[str, Any]:
    """Public platform capability status — never exposes key material.

    AI reviews are available to any user who has configured their own provider.
    ``platform_key_configured`` is reported honestly so operators can see that a
    legacy server key is present but **no longer used** for user reviews.
    """
    return {
        "mode": "bring_your_own_key",
        "enabled": True,
        "user_key_required": True,
        "platform_key_configured": settings.ai_configured,
        "platform_key_used_for_user_reviews": False,
        "model": None,
        "base_url": None,
        "consent_required": True,
        "providers": [p["id"] for p in provider_registry.public_provider_list()],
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
    '"critical|high|medium|low|info","file":"...","line":1,"fix_example":"..."}]}\n'
    "Rules: 1..12 recommendations; severity must be one of the five listed; "
    "line must be a positive integer taken from the finding when applicable "
    "(use 0 if not file-specific); message must be 1..1500 characters of "
    "concrete advice (what to change and how); fix_example is an optional short "
    "corrected code snippet (max 800 characters); do not invent findings that "
    "are not in the input; do not include code secrets; do not state that a "
    "vulnerability is confirmed — you are providing guidance, not verification."
)


def review(
    scan: dict[str, Any],
    findings: list[dict[str, Any]],
    *,
    consent: bool,
    credentials: ProviderCredentials | None = None,
) -> list[dict[str, Any]]:
    """Ask the **user's own** provider for remediation recommendations.

    Raises AIUnavailable when the user has no usable configuration, AIError on
    transport/parse failures. Returns a validated list of recommendation dicts,
    each carrying ``source="ai"`` and ``verified=False``.
    """
    if not consent:
        raise AIError(
            "Explicit user consent is required before source-derived data is "
            "sent to the AI provider."
        )
    if credentials is None or not (credentials.api_key or "").strip():
        raise AIUnavailable(
            "No AI provider is configured for your account. Add your own API key in "
            "Settings -> AI Provider to enable AI-assisted reviews. Rule-based scanning "
            "continues to work without one."
        )
    if not (credentials.model or "").strip():
        raise AIUnavailable(
            "No model is selected in your AI provider configuration. "
            "Choose a model in Settings -> AI Provider."
        )
    try:
        base_url = provider_registry.resolve_base_url(
            credentials.provider,
            credentials.base_url if credentials.provider == "custom" else None,
        )
    except provider_registry.ProviderConfigError as exc:
        raise AIUnavailable(str(exc)) from None

    # circuit breaker: after repeated consecutive transport failures the
    # provider is skipped for a cooldown instead of piling up doomed calls.
    # Never fabricates results — an open circuit surfaces an honest error.
    _breaker = f"ai:{credentials.provider}:{base_url}"
    if not circuit.allow(_breaker):
        err = AIError(
            "Your AI provider is temporarily unavailable (repeated failures "
            "recently). Try again in about a minute — nothing was sent."
        )
        err.category = provider_registry.PROVIDER_UNAVAILABLE  # type: ignore[attr-defined]
        raise err

    payload = build_payload(scan, findings)
    body = {
        "model": credentials.model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": payload},
        ],
    }
    req = Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + credentials.api_key.strip(),
            "Content-Type": "application/json",
            "User-Agent": f"AegisReview/{settings.VERSION}",
        },
        method="POST",
    )
    try:
        with urlopen(req, timeout=settings.AI_TIMEOUT_SECONDS) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        # The provider's body may echo the key back; we never read it into the
        # message shown to the user.
        code = int(exc.code)
        status, message = provider_registry._classify_http(code)
        if status == provider_registry.PROVIDER_UNAVAILABLE:
            circuit.record_failure(_breaker)   # 429/5xx — transient, count it
        err = AIError(message)
        err.category = status          # type: ignore[attr-defined]
        err.http_status = code         # type: ignore[attr-defined]
        raise err from None
    except (URLError, TimeoutError, OSError):
        circuit.record_failure(_breaker)
        err = AIError(
            f"The AI provider could not be reached within "
            f"{settings.AI_TIMEOUT_SECONDS}s."
        )
        err.category = provider_registry.PROVIDER_UNAVAILABLE  # type: ignore[attr-defined]
        raise err from None

    try:
        envelope = json.loads(raw)
        content = envelope["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        err = AIError("AI provider returned an unexpected response shape.")
        err.category = provider_registry.CONFIGURATION_ERROR  # type: ignore[attr-defined]
        raise err from None
    if not isinstance(content, str):
        err = AIError("AI provider returned a non-text response.")
        err.category = provider_registry.CONFIGURATION_ERROR  # type: ignore[attr-defined]
        raise err from None

    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()

    try:
        decoded = json.loads(text)
        items = decoded["recommendations"]
        if not isinstance(items, list):
            raise TypeError("recommendations is not a list")
    except (json.JSONDecodeError, KeyError, TypeError):
        err = AIError("AI provider did not return valid JSON recommendations.")
        err.category = provider_registry.CONFIGURATION_ERROR  # type: ignore[attr-defined]
        raise err from None

    circuit.record_success(_breaker)

    out: list[dict[str, Any]] = []
    for item in items[: settings.AI_MAX_FINDINGS]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()[:255]
        message = str(item.get("message") or "").strip()[:1500]
        severity = str(item.get("severity") or "info").lower()
        file = str(item.get("file") or "")[:512]
        fix_example = str(item.get("fix_example") or "").strip()[:800]
        try:
            line = max(0, int(item.get("line") or 0))
        except (TypeError, ValueError):
            line = 0
        if not title or not message:
            continue
        if severity not in SEVERITIES:
            severity = "info"
        out.append(
            {
                "title": title,
                "message": message,
                "severity": severity,
                "file": file,
                "line": line,
                "fix_example": fix_example,
                # provenance: an AI suggestion is never a confirmed finding
                "source": "ai",
                "verified": False,
            }
        )
    if not out:
        err = AIError("AI provider returned no usable recommendations.")
        err.category = provider_registry.CONFIGURATION_ERROR  # type: ignore[attr-defined]
        raise err from None
    return out
