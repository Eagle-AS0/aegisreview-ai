import re
from dataclasses import dataclass

SECRET_PATTERN = re.compile(
    r"(\b(?:password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*[\"'])[^\"']{4,}([\"'])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Rule:
    rule_id: str
    title: str
    severity: str
    pattern: re.Pattern[str]
    description: str
    recommendation: str


RULES = (
    Rule(
        "PY-SQLI-001",
        "Possible SQL injection",
        "high",
        re.compile(
            r"(?:execute|executemany)\s*\(\s*(?:f[\"']|[\"'][^\"']*[\"']\s*(?:%|\.format\s*\(|\+))",
            re.IGNORECASE,
        ),
        "SQL text appears to be assembled using string interpolation or concatenation.",
        "Use parameterized queries and pass user-controlled values as query parameters.",
    ),
    Rule(
        "WEB-XSS-001",
        "Possible cross-site scripting",
        "medium",
        re.compile(r"\.innerHTML\s*=\s*(?![\"'])", re.IGNORECASE),
        "A value is assigned to innerHTML, which can interpret attacker-controlled markup.",
        "Prefer textContent or a framework's escaped rendering; sanitize only when HTML is required.",
    ),
    Rule(
        "CMD-INJECTION-001",
        "Shell command execution",
        "high",
        re.compile(
            r"(?:os\.system\s*\(|subprocess\.(?:run|call|Popen)\s*\(.*shell\s*=\s*True)",
            re.IGNORECASE,
        ),
        "The code invokes a shell command, which can become command injection when arguments are untrusted.",
        "Use a fixed executable with an argument list and keep shell execution disabled.",
    ),
    Rule(
        "UNSAFE-DESERIALIZATION-001",
        "Unsafe deserialization",
        "high",
        re.compile(r"(?:pickle\.(?:load|loads)|eval)\s*\(", re.IGNORECASE),
        "This operation can execute attacker-controlled data or construct unsafe objects.",
        "Avoid deserializing untrusted input; use a constrained data format such as JSON.",
    ),
    Rule(
        "YAML-UNSAFE-001",
        "Potentially unsafe YAML loading",
        "high",
        re.compile(r"yaml\.load\s*\((?![^)]*Loader\s*=\s*yaml\.SafeLoader)", re.IGNORECASE),
        "yaml.load may construct arbitrary Python objects when used without a safe loader.",
        "Use yaml.safe_load for untrusted YAML input.",
    ),
    Rule(
        "SECRET-HARDCODED-001",
        "Possible hardcoded credential",
        "high",
        SECRET_PATTERN,
        "A credential-like value appears to be embedded directly in source code.",
        "Load credentials from a secret manager or environment configuration and rotate exposed values.",
    ),
    Rule(
        "PATH-TRAVERSAL-001",
        "Untrusted value used as a file path",
        "medium",
        re.compile(r"\bopen\s*\([^)]*(?:request|query|params|args)\b", re.IGNORECASE),
        "A request-derived value appears to reach a file operation without visible path validation.",
        "Resolve paths against an allowed base directory and reject paths outside that directory.",
    ),
)

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".c": "C",
    ".h": "C",
    ".cc": "C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".php": "PHP",
    ".rb": "Ruby",
    ".go": "Go",
    ".sql": "SQL",
}


def detect_language(file_name: str) -> str:
    extension = "." + file_name.replace("\\", "/").rsplit(".", 1)[-1].lower() if "." in file_name else ""
    language = LANGUAGES.get(extension)
    if language is None:
        raise ValueError("Unsupported file extension. Supported extensions: " + ", ".join(sorted(LANGUAGES)))
    return language


def redact_sensitive_line(line: str) -> str:
    return SECRET_PATTERN.sub(r"\1[REDACTED]\2", line.strip())[:1000]


def scan_source(source_code: str) -> list[dict[str, str | int]]:
    findings: list[dict[str, str | int]] = []
    for line_number, line in enumerate(source_code.splitlines(), start=1):
        for rule in RULES:
            if rule.pattern.search(line):
                findings.append(
                    {
                        "rule_id": rule.rule_id,
                        "title": rule.title,
                        "severity": rule.severity,
                        "line_number": line_number,
                        "description": rule.description,
                        "recommendation": rule.recommendation,
                        "code_snippet": redact_sensitive_line(line),
                        "source": "static",
                    }
                )
    return findings
