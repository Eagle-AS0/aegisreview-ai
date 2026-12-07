import json
from urllib.error import URLError
from urllib.request import Request, urlopen

from pydantic import BaseModel, Field, ValidationError

from app.core.config import settings
from app.services.analyzer import redact_sensitive_line


class AIReviewFinding(BaseModel):
    rule_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=255)
    severity: str
    line_number: int = Field(ge=1)
    description: str = Field(min_length=1, max_length=2000)
    recommendation: str = Field(min_length=1, max_length=2000)


def review_with_ai(source_code: str, language: str) -> list[dict[str, str | int]]:
    if not settings.AI_ENABLED or not settings.AI_API_KEY or not settings.AI_MODEL:
        raise RuntimeError("AI analysis is not configured on the server")

    body = {
        "model": settings.AI_MODEL,
        "temperature": 0,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Review the supplied source code for concrete security vulnerabilities. "
                    "Return only JSON: {\"findings\":[{\"rule_id\":\"...\",\"title\":\"...\","
                    "\"severity\":\"critical|high|medium|low|info\",\"line_number\":1,"
                    "\"description\":\"...\",\"recommendation\":\"...\"}]}. "
                    "Use exact 1-based line numbers. Do not invent findings; return an empty array if none."
                ),
            },
            {"role": "user", "content": f"Language: {language}\nSource code:\n{source_code}"},
        ],
    }
    request = Request(
        settings.AI_BASE_URL.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + settings.AI_API_KEY,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=settings.AI_TIMEOUT_SECONDS) as response:
            provider_response = json.loads(response.read().decode("utf-8"))
    except (URLError, TimeoutError):
        raise RuntimeError("AI provider request failed") from None
    except json.JSONDecodeError:
        raise RuntimeError("AI provider returned an invalid response") from None

    try:
        content = provider_response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise RuntimeError("AI provider returned an invalid response") from None
    if not isinstance(content, str):
        raise RuntimeError("AI provider returned an invalid response")
    if content.startswith("```"):
        content = content.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        decoded = json.loads(content)
        raw_findings = decoded["findings"]
        if not isinstance(raw_findings, list):
            raise TypeError
    except (json.JSONDecodeError, KeyError, TypeError):
        raise RuntimeError("AI provider returned malformed findings") from None

    source_lines = source_code.splitlines()
    findings: list[dict[str, str | int]] = []
    for raw_finding in raw_findings:
        try:
            item = AIReviewFinding.model_validate(raw_finding)
            severity = item.severity.lower()
            if severity not in {"critical", "high", "medium", "low", "info"}:
                raise ValueError
            if item.line_number > len(source_lines):
                raise ValueError
        except (ValidationError, ValueError):
            raise RuntimeError("AI provider returned invalid finding data") from None
        findings.append(
            {
                "rule_id": "AI-" + item.rule_id,
                "title": item.title,
                "severity": severity,
                "line_number": item.line_number,
                "description": item.description,
                "recommendation": item.recommendation,
                "code_snippet": redact_sensitive_line(source_lines[item.line_number - 1]),
                "source": "ai",
            }
        )
    return findings
