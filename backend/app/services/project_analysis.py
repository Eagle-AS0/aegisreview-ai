import json
import re
import stat
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from app.core.config import settings
from app.services.analyzer import LANGUAGES, redact_sensitive_line, scan_source

MAX_ARCHIVE_ENTRIES = 2_000
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_MEMBER_BYTES = 1 * 1024 * 1024
MAX_SOURCE_BYTES = settings.MAX_ANALYSIS_BYTES
MAX_COMPRESSION_RATIO = 100
IGNORED_DIRECTORIES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "node_modules",
    "vendor",
    "dist",
    "build",
    "coverage",
    "__pycache__",
}
CONFIG_EXTENSIONS = {".cfg", ".conf", ".ini", ".json", ".properties", ".toml", ".yaml", ".yml"}
MANIFEST_NAMES = {
    "cargo.toml",
    "composer.json",
    "dockerfile",
    "go.mod",
    "package.json",
    "pyproject.toml",
    "requirements.txt",
}
LOCKFILE_NAMES = {
    "bun.lock",
    "bun.lockb",
    "cargo.lock",
    "composer.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "poetry.lock",
    "uv.lock",
    "yarn.lock",
}


class ProjectArchiveError(ValueError):
    def __init__(self, detail: str, status_code: int = 422) -> None:
        super().__init__(detail)
        self.status_code = status_code


@dataclass(frozen=True)
class ProjectInspection:
    findings: list[dict[str, Any]]
    technologies: list[str]
    structure: list[str]
    reviewed_file_count: int
    skipped_file_count: int


def _is_ignored(path: PurePosixPath) -> bool:
    return any(part.lower() in IGNORED_DIRECTORIES for part in path.parts)


def _is_configuration_file(path: PurePosixPath) -> bool:
    name = path.name.lower()
    return (
        path.suffix.lower() in CONFIG_EXTENSIONS
        or path.suffix.lower() == ".sql"
        or name in MANIFEST_NAMES
        or name in LOCKFILE_NAMES
        or (name.startswith("requirements") and name.endswith(".txt"))
        or name == "docker-compose"
        or name.startswith("docker-compose.")
        or (
            name.startswith(".env")
            and not name.endswith((".example", ".sample", ".template"))
        )
    )


def _validate_archive(infos: list[zipfile.ZipInfo]) -> None:
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        raise ProjectArchiveError(f"Archive contains more than {MAX_ARCHIVE_ENTRIES} entries", 413)

    total_size = 0
    for info in infos:
        name = info.filename
        path = PurePosixPath(name)
        windows_path = PureWindowsPath(name)
        raw_parts = name.split("/")
        if (
            not name
            or "\x00" in name
            or "\\" in name
            or "//" in name
            or path.is_absolute()
            or windows_path.drive
            or any(part in {".", ".."} for part in raw_parts)
        ):
            raise ProjectArchiveError(f"Unsafe archive path: {name[:160]}")
        if info.flag_bits & 0x1:
            raise ProjectArchiveError("Encrypted archive entries are not supported")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == stat.S_IFLNK:
            raise ProjectArchiveError(f"Symbolic links are not allowed: {name[:160]}")
        if info.file_size < 0 or info.compress_size < 0:
            raise ProjectArchiveError("Archive contains an invalid entry size")
        total_size += info.file_size
        if total_size > MAX_UNCOMPRESSED_BYTES:
            raise ProjectArchiveError("Archive expands beyond the 50 MB analysis limit", 413)
        if info.file_size and (
            info.compress_size == 0 or info.file_size / info.compress_size > MAX_COMPRESSION_RATIO
        ):
            raise ProjectArchiveError(f"Archive entry has an unsafe compression ratio: {name[:160]}", 413)


def _finding(
    *,
    file_path: str,
    rule_id: str,
    title: str,
    severity: str,
    line_number: int,
    description: str,
    recommendation: str,
    code_snippet: str,
) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "title": title,
        "severity": severity,
        "line_number": line_number,
        "description": description,
        "recommendation": recommendation,
        "code_snippet": code_snippet,
        "source": "static",
        "file_path": file_path,
    }


def _dependency_findings(path: PurePosixPath, content: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    name = path.name.lower()
    if name == "package.json":
        try:
            manifest = json.loads(content)
        except json.JSONDecodeError:
            return [
                _finding(
                    file_path=path.as_posix(),
                    rule_id="DEPENDENCY-MANIFEST-001",
                    title="Dependency manifest could not be parsed",
                    severity="info",
                    line_number=1,
                    description="The package manifest was not valid JSON, so dependency pinning checks were skipped.",
                    recommendation="Validate the manifest syntax and re-run the project review.",
                    code_snippet=redact_sensitive_line(content.splitlines()[0] if content.splitlines() else ""),
                )
            ]
        for section in ("dependencies", "devDependencies", "optionalDependencies"):
            packages = manifest.get(section, {})
            if not isinstance(packages, dict):
                continue
            for package, version in packages.items():
                if isinstance(version, str) and version.lower() in {"*", "latest"}:
                    findings.append(
                        _finding(
                            file_path=path.as_posix(),
                            rule_id="DEPENDENCY-UNBOUNDED-001",
                            title="Dependency uses an unbounded version",
                            severity="medium",
                            line_number=1,
                            description=f"{package} is declared as {version!r}, which does not constrain the installed version.",
                            recommendation="Use an intentional version range and commit a lockfile; review updates before deployment.",
                            code_snippet=f'"{package}": "{version}"',
                        )
                    )
        return findings

    if name.startswith("requirements") and name.endswith(".txt"):
        for line_number, line in enumerate(content.splitlines(), start=1):
            candidate = line.strip()
            if not candidate or candidate.startswith(("#", "-")):
                continue
            if re.match(r"[A-Za-z0-9_.-]+(?:\[[A-Za-z0-9_,.-]+\])?\s*(?:===|==)", candidate):
                continue
            package = re.split(r"[<>=!~;\s\[]", candidate, maxsplit=1)[0]
            findings.append(
                _finding(
                    file_path=path.as_posix(),
                    rule_id="DEPENDENCY-UNPINNED-001",
                    title="Python dependency is not exactly pinned",
                    severity="low",
                    line_number=line_number,
                    description=f"{package or 'A dependency'} does not use an exact version pin in this requirements file.",
                    recommendation="Pin reviewed dependency versions and maintain a lockfile or reproducible constraints file.",
                    code_snippet=redact_sensitive_line(line),
                )
            )
    return findings


def _config_findings(path: PurePosixPath, content: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    lowered_name = path.name.lower()
    if lowered_name.startswith(".env") and lowered_name not in {
        ".env.example",
        ".env.sample",
        ".env.template",
    }:
        findings.append(
            _finding(
                file_path=path.as_posix(),
                rule_id="CONFIG-ENV-FILE-001",
                title="Environment file included in project archive",
                severity="medium",
                line_number=1,
                description="Environment files can contain deployment credentials. The review does not store their contents.",
                recommendation="Keep real environment files out of source control and rotate any credentials that may have been exposed.",
                code_snippet="[environment file contents omitted]",
            )
        )

    checks = (
        (
            "CONFIG-CORS-WILDCARD-001",
            "Wildcard CORS origin",
            "high",
            re.compile(r"allow_origins\s*[:=]\s*\[[^\]]*['\"]\*['\"]", re.IGNORECASE),
            "A wildcard origin allows browser requests from any website.",
            "Restrict allowed origins to the trusted application domains.",
        ),
        (
            "CONFIG-DEBUG-001",
            "Debug mode enabled",
            "medium",
            re.compile(r"(?:\bDEBUG\s*[:=]\s*(?:true|True|1)\b|^\s*debug\s*:\s*true\b)", re.IGNORECASE | re.MULTILINE),
            "Debug mode appears to be enabled in a project configuration.",
            "Disable debug mode in production and keep detailed errors out of public responses.",
        ),
        (
            "CONFIG-DOCKER-PRIVILEGED-001",
            "Privileged container configuration",
            "high",
            re.compile(r"^\s*privileged\s*:\s*true\b", re.IGNORECASE | re.MULTILINE),
            "A container is configured with elevated host privileges.",
            "Remove privileged mode and grant only the specific capabilities the service requires.",
        ),
        (
            "DATABASE-PUBLIC-GRANT-001",
            "Broad database permissions granted to PUBLIC",
            "high",
            re.compile(r"^\s*GRANT\s+ALL(?:\s+PRIVILEGES)?\s+ON\b.*\bTO\s+PUBLIC\b", re.IGNORECASE | re.MULTILINE),
            "A database permission statement grants broad privileges to every database role.",
            "Grant only the required privileges to named application roles.",
        ),
        (
            "DATABASE-RLS-DISABLED-001",
            "Row-level security disabled",
            "medium",
            re.compile(r"^\s*ALTER\s+TABLE\b.*\bDISABLE\s+ROW\s+LEVEL\s+SECURITY\b", re.IGNORECASE | re.MULTILINE),
            "A database migration disables row-level security for a table.",
            "Confirm this is intentional and enforce equivalent access controls before disabling row-level security.",
        ),
    )
    lines = content.splitlines()
    for rule_id, title, severity, pattern, description, recommendation in checks:
        match = pattern.search(content)
        if match:
            line_number = content.count("\n", 0, match.start()) + 1
            line = lines[line_number - 1] if line_number <= len(lines) else ""
            findings.append(
                _finding(
                    file_path=path.as_posix(),
                    rule_id=rule_id,
                    title=title,
                    severity=severity,
                    line_number=line_number,
                    description=description,
                    recommendation=recommendation,
                    code_snippet=redact_sensitive_line(line),
                )
            )

    findings.extend(_dependency_findings(path, content))
    return findings


def _technologies(paths: list[PurePosixPath], contents: dict[str, str]) -> list[str]:
    found = {LANGUAGES[path.suffix.lower()] for path in paths if path.suffix.lower() in LANGUAGES}
    names = {path.name.lower() for path in paths}
    if any(name.startswith("requirements") and name.endswith(".txt") for name in names) or "pyproject.toml" in names:
        found.add("Python")
    if "package.json" in names:
        found.add("Node.js")
    if any(name.startswith("docker-compose.") for name in names) or "docker-compose" in names:
        found.add("Docker Compose")
    if "dockerfile" in names:
        found.add("Docker")

    manifest_text = "\n".join(contents.get(path.as_posix(), "") for path in paths if path.name.lower() in MANIFEST_NAMES)
    framework_signatures = {
        "Angular": re.compile(r'"@angular/core"\s*:', re.IGNORECASE),
        "Django": re.compile(r"\bdjango\b", re.IGNORECASE),
        "Express": re.compile(r'"express"\s*:', re.IGNORECASE),
        "FastAPI": re.compile(r"\bfastapi\b", re.IGNORECASE),
        "Flask": re.compile(r"\bflask\b", re.IGNORECASE),
        "Next.js": re.compile(r'"next"\s*:', re.IGNORECASE),
        "React": re.compile(r'"react"\s*:', re.IGNORECASE),
        "Spring": re.compile(r"\bspring-boot\b", re.IGNORECASE),
        "Vue": re.compile(r'"vue"\s*:', re.IGNORECASE),
    }
    found.update(name for name, signature in framework_signatures.items() if signature.search(manifest_text))
    return sorted(found, key=str.casefold)


def inspect_project_archive(archive_bytes: bytes) -> ProjectInspection:
    try:
        archive = zipfile.ZipFile(BytesIO(archive_bytes))
    except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile) as error:
        raise ProjectArchiveError("Upload must be a valid ZIP archive") from error

    with archive:
        infos = archive.infolist()
        _validate_archive(infos)

        paths: list[PurePosixPath] = []
        structure: set[str] = set()
        contents: dict[str, str] = {}
        findings: list[dict[str, Any]] = []
        skipped = 0
        reviewed = 0
        for info in infos:
            path = PurePosixPath(info.filename)
            if info.is_dir():
                if _is_ignored(path):
                    continue
                structure.add(path.as_posix().rstrip("/") + "/")
                continue
            if _is_ignored(path):
                skipped += 1
                continue
            structure.add(path.as_posix())
            structure.update(parent.as_posix() + "/" for parent in path.parents if parent.as_posix() != ".")
            source_file = path.suffix.lower() in LANGUAGES
            configuration_file = _is_configuration_file(path)
            if not source_file and not configuration_file:
                skipped += 1
                continue
            per_file_limit = MAX_SOURCE_BYTES if source_file else MAX_MEMBER_BYTES
            if info.file_size > per_file_limit:
                skipped += 1
                continue
            try:
                with archive.open(info) as member:
                    raw = member.read(per_file_limit + 1)
            except (OSError, RuntimeError, zipfile.BadZipFile) as error:
                raise ProjectArchiveError(f"Could not read archive entry: {info.filename[:160]}") from error
            if len(raw) != info.file_size or len(raw) > per_file_limit:
                raise ProjectArchiveError(f"Archive entry size mismatch: {info.filename[:160]}")
            if b"\x00" in raw:
                skipped += 1
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                skipped += 1
                continue

            paths.append(path)
            contents[path.as_posix()] = text
            reviewed += 1
            file_findings = scan_source(text)
            if configuration_file:
                file_findings.extend(_config_findings(path, text))
            for item in file_findings:
                findings.append({**item, "file_path": path.as_posix()})

        has_package_manifest = any(path.name.lower() == "package.json" for path in paths)
        has_package_lock = any(path.name.lower() in LOCKFILE_NAMES for path in paths)
        if has_package_manifest and not has_package_lock:
            manifest = next(path for path in paths if path.name.lower() == "package.json")
            findings.append(
                _finding(
                    file_path=manifest.as_posix(),
                    rule_id="DEPENDENCY-LOCKFILE-001",
                    title="Package lockfile not found",
                    severity="low",
                    line_number=1,
                    description="A package.json manifest is present, but no recognized package-manager lockfile was found.",
                    recommendation="Commit the lockfile for the package manager used by the project to improve reproducibility and reviewability.",
                    code_snippet=manifest.name,
                )
            )

        unique_findings: dict[tuple[str, str, int], dict[str, Any]] = {}
        for item in findings:
            unique_findings[(item["file_path"], item["rule_id"], item["line_number"])] = item
        if reviewed == 0:
            raise ProjectArchiveError("No supported text source or configuration files were found in the archive")

        return ProjectInspection(
            findings=list(unique_findings.values()),
            technologies=_technologies(paths, contents),
            structure=sorted(structure, key=str.casefold),
            reviewed_file_count=reviewed,
            skipped_file_count=skipped,
        )


def calculate_health_score(findings: list[dict[str, Any]]) -> int:
    deductions = {"critical": 25, "high": 15, "medium": 8, "low": 3, "info": 0}
    return max(0, 100 - sum(deductions[item["severity"]] for item in findings))


HEALTH_SCORE_EXPLANATION = (
    "Rules-based estimate: start at 100 and deduct 25 per critical, 15 per high, "
    "8 per medium, and 3 per low finding (floor 0). It is not a guarantee of security."
)
