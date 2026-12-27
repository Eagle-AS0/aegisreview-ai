"""FastAPI application: JSON API + static dashboard."""

from __future__ import annotations

import io
import os
import logging
import hashlib
from functools import lru_cache
import json
import secrets
import time
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import and_, func, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..db import (
    AIConnectionTest,
    AIRecommendation,
    ALL_PERMISSIONS,
    AI_TICKET_CATEGORIES,
    Finding,
    PlatformSetting,
    Project,
    ProjectFile,
    ProjectHealthScore,
    OAuthCode,
    ApiKey,
    ApiRequestLog,
    Report,
    ROLE_PERMISSIONS,
    Scan,
    ScanJob,
    ScanStatus,
    SessionLocal,
    SupportedLanguage,
    SystemLog,
    SystemNotification,
    DeveloperRequest,
    DeveloperApprovalEvent,
    UserPermission,
    DEVELOPER_PERMISSIONS,
    effective_permissions,
    LegalConsent,
    UserIdentity,
    SupportTicket,
    FindingVerification,
    ProjectMessage,
    ReviewRequest,
    REVIEW_TRANSITIONS,
    new_id,
    TicketMessage,
    TicketStatus,
    TICKET_CATEGORIES,
    User,
    UserRole,
    DEFAULT_PLATFORM_SETTINGS,
    init_db,
    permissions_for_role,
    set_setting,
    utcnow,
)
from .. import ai as ai_module
from .. import byok as byok_service
from .. import reviews as review_service
from .. import ratelimit as rl
from .. import redis_client as redis_client_module
from .. import jobs as jobs_queue
from .. import metrics as app_metrics
from .. import diagnostics as diag
from .. import crypto as crypto_module
from .. import providers as provider_registry
from ..engine import rules as rule_registry
from ..engine.analyzer import ENGINE_VERSION, analyze_source, scan_path
from ..engine.exporters import export as export_report
from ..engine.languages import EXT_MAP, SUPPORTED as ENGINE_LANGUAGES
from ..engine.models import ScanResult, FileReport
from ..engine.policy import Policy
from ..engine.rules import RULES
from .. import repofetch
from ..security import (
    CurrentUser,
    Db,
    OptionalUser,
    SuperAdminUser,
    SupportUser,
    access_token,
    decode,
    hash_password,
    has_permission,
    refresh_token,
    admin_permission,
    require_permission,
    verify_password,
)
from .schemas import (
    AdminCreateIn,
    AdminUserUpdate,
    AIRecommendationOut,
    PlatformSettingsIn,
    AIProviderConfigIn,
    AIProviderTestIn,
    AIReviewIn,
    TicketMessageIn,
    ChangePasswordIn,
    DeveloperProfileIn,
    OnboardingIn,
    ReviewNoteIn,
    ApproveDeveloperIn,
    DeveloperPermissionsIn,
    SuspendDeveloperIn,
    UnlinkIdentityIn,
    TicketMessageOut,
    HealthScoreOut,
    LanguageIn,
    LanguageOut,
    LanguageUpdate,
    NotificationOut,
    ProfileIn,
    RepoScanIn,
    ApiKeyCreateIn,
    ApiKeyCreatedOut,
    ApiKeyOut,
    FindingOut,
    FindingLiteOut,
    LoginIn,
    ProjectAssignIn,
    ProjectIn,
    ProjectOut,
    RefreshIn,
    RegisterIn,
    ReportIn,
    ReportOut,
    RuleOut,
    ScanDetail,
    ScanSummary,
    SnippetIn,
    StatsOut,
    TicketIn,
    TicketOut,
    FindingVerdictIn,
    ReviewAssignIn,
    ReviewCompleteIn,
    ReviewMessageIn,
    ReviewMessageOut,
    ReviewRequestIn,
    ReviewRequestOut,
    ReviewStatusIn,
    TicketRespondIn,
    TicketStatusIn,
    TokenOut,
    TriageIn,
    UserOut,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

# Serverless runtimes (Vercel) may not execute ASGI lifespan hooks, so the
# bootstrap below also runs at import time; the flag keeps it single-shot.
_bootstrapped = False


def bootstrap() -> None:
    """Idempotent startup: schema, language registry, demo seed."""
    global _bootstrapped
    if _bootstrapped:
        return
    init_db()
    seed_supported_languages()
    if settings.SEED_DEMO:
        seed_demo()
    ensure_admin_from_env()
    _bootstrapped = True


@asynccontextmanager
async def lifespan(_: FastAPI):
    bootstrap()
    if settings.LOG_FORMAT == "json":
        import json as _json

        class _JsonFormatter(logging.Formatter):
            def format(self, record: logging.LogRecord) -> str:
                payload = {
                    "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)),
                    "level": record.levelname,
                    "logger": record.name,
                    "message": record.getMessage(),
                }
                if record.exc_info:
                    payload["exc"] = self.formatException(record.exc_info)
                return _json.dumps(payload)

        handler = logging.StreamHandler()
        handler.setFormatter(_JsonFormatter())
        logging.getLogger().handlers = [handler]
        for name in ("aegis.api", "uvicorn.access", "uvicorn.error", "aegis.jobs", "aegis.redis"):
            lg = logging.getLogger(name)
            lg.handlers = [handler]
            lg.propagate = False
    yield


logger = logging.getLogger("aegis.api")

app = FastAPI(
    title=f"{settings.PROJECT_NAME} API",
    version=settings.VERSION,
    lifespan=lifespan,
    description=(
        f"Deterministic static security analysis: {len(rule_registry.RULES)} rules, "
        "taint traces, risk scoring, SARIF export and a CI policy gate. "
        "No LLM required."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.add_middleware(GZipMiddleware, minimum_size=200)

# multi-factor sign-in: OAuth providers + e-mail flows (docs/11-auth-setup.md)
from .auth_email import _origin as _email_origin, email_ready, router as auth_email_router  # noqa: E402
from ..security import require_real_db  # noqa: E402
from ..legal import TERMS_VERSION, PRIVACY_VERSION, LEGAL_LAST_UPDATED  # noqa: E402
from .oauth import router as oauth_router  # noqa: E402

app.include_router(oauth_router)
app.include_router(auth_email_router)


@app.middleware("http")
async def observability(request: Request, call_next):
    """Request-ID + structured access log + latency metrics.

    Every response carries X-Request-ID (inbound value echoed, else a fresh
    id) so a user-reported problem maps to exactly one log line. The log line
    contains method, route template, status and duration — never URLs with
    query strings, tokens, keys or payloads.
    """
    request_id = request.headers.get("x-request-id") or new_id()
    started = time.perf_counter()
    request.state.request_id = request_id
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.exception("unhandled error on %s %s [rid=%s]",
                         request.method, request.url.path, request_id)
        app_metrics.incr("aegis_http_errors_total", method=request.method)
        # safe diagnostics ring (Super-Admin visible via /api/admin/diagnostics)
        _route = getattr(request.scope.get("route"), "path", None) \
            or app_metrics.route_template(request.url.path)
        diag.record(_route, request.method, request_id, exc)
        raise
    duration = time.perf_counter() - started
    response.headers["X-Request-ID"] = request_id
    # Baseline browser protections on every response this process serves
    # (the Vercel CDN copy of the static shell gets the same set from
    # vercel.json). Deliberately no script-src CSP here: two shipped pages
    # still carry inline scripts, so a strict policy is tracked as backlog
    # rather than breaking them silently.
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault(
        "Strict-Transport-Security", "max-age=63072000; includeSubDomains")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'",
    )
    if request.url.path.startswith("/api/auth/"):
        # Token-minting responses must never sit in a shared/browser cache.
        response.headers.setdefault("Cache-Control", "no-store")
    route = request.scope.get("route")
    template = getattr(route, "path", None) or app_metrics.route_template(request.url.path)
    app_metrics.incr("aegis_http_requests_total",
                     method=request.method, route=template, status=str(response.status_code))
    app_metrics.observe_latency("aegis_http_request_duration_seconds", duration,
                                route=template)
    if request.url.path.startswith("/api"):
        logger.info("%s %s -> %s %.1fms [rid=%s]", request.method, template,
                    response.status_code, duration * 1000, request_id)
    return response


@app.middleware("http")
async def private_pages_noindex(request: Request, call_next):
    """Defense-in-depth: the app shell, API docs and OpenAPI schema are
    machine-private. Public pages are served with index,follow (their HTML
    carries canonical + meta robots); /app also carries a noindex meta tag
    because on Vercel it is served statically without this header."""
    response = await call_next(request)
    path = request.url.path
    if path == "/app" or path.startswith("/app/") or path == "/admin" or path.startswith("/admin/") \
            or path == "/superadmin" or path.startswith("/superadmin/") \
            or path == "/settings/ai-provider" or path.startswith("/settings/ai-provider/") or path in (
        "/docs", "/redoc", "/openapi.json"
    ):
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s or "project"


def persist_scan(db: Session, result: ScanResult, *, target: str, kind: str,
                 owner: User, project_id: str | None = None) -> Scan:
    c = result.counts
    scan = Scan(
        owner_id=owner.id,
        project_id=project_id,
        target=target[:512],
        source_kind=kind,
        status=ScanStatus.COMPLETE,
        score=result.score,
        grade=result.grade,
        verdict=result.verdict,
        risk_points=int(result.risk_points),
        n_critical=c["critical"], n_high=c["high"], n_medium=c["medium"],
        n_low=c["low"], n_info=c["info"],
        files_scanned=len(result.scannable_files),
        lines_scanned=result.total_lines,
        duration_ms=result.duration_ms,
        engine_version=ENGINE_VERSION,
    )
    db.add(scan)
    db.flush()

    for f in result.findings:
        db.add(
            Finding(
                scan_id=scan.id,
                rule_id=f.rule_id,
                title=f.title,
                severity=f.severity,
                confidence=f.confidence,
                cwe=f.cwe,
                owasp=f.owasp,
                file=f.file,
                language=f.language,
                line=f.line,
                column=f.column,
                code=f.code,
                message=f.message,
                why=f.why,
                fix_hint=f.fix_hint,
                fix_example=f.fix_example,
                vuln_example=f.vuln_example,
                fingerprint=f.fingerprint,
                tags_json=json.dumps(f.tags),
                references_json=json.dumps(f.references),
                evidence_json=json.dumps(
                    [{"line": e.line, "code": e.code, "role": e.role} for e in f.evidence]
                ),
            )
        )

    # PDF M11: project health score history, one row per completed scan
    if project_id:
        db.add(
            ProjectHealthScore(
                project_id=project_id, scan_id=scan.id,
                score=result.score, grade=result.grade,
            )
        )

    # PDF M14: notify the owner that the analysis finished
    total = sum(result.counts.values())
    notify(
        db, owner.id,
        "Analysis complete",
        f"{target} — score {result.score}/100 ({total} finding{'s' if total != 1 else ''})",
        scan_id=scan.id,
    )
    log_action(
        db, owner, "scan.completed",
        f"{kind} scan of {target}: score {result.score}/100, {total} findings",
    )
    db.commit()
    db.refresh(scan)
    return scan


def rebuild_result(scan: Scan) -> ScanResult:
    """Rehydrate an engine ScanResult from a stored scan (for re-export)."""
    from ..engine.models import FileReport, Finding as EFinding, Evidence

    # Developer verdict notes from THIS scan's review requests — reports show
    # the developer's assessment next to a verified finding, attributed.
    from sqlalchemy.orm import object_session
    db = object_session(scan)
    verdict_notes: dict[str, str] = {}
    if db is not None:
        for v in (
            db.query(FindingVerification)
            .join(ReviewRequest, FindingVerification.review_request_id == ReviewRequest.id)
            .filter(
                ReviewRequest.scan_id == scan.id,
                FindingVerification.verdict.in_(("verified", "false_positive")),
            )
            .order_by(FindingVerification.updated_at.desc())
            .all()
        ):
            verdict_notes.setdefault(v.finding_id, v.notes or "")

    files: dict[str, FileReport] = {}
    for f in scan.findings:
        fr = files.setdefault(f.file, FileReport(path=f.file, language=f.language, lines=0))
        fr.findings.append(
            EFinding(
                rule_id=f.rule_id, title=f.title, severity=f.severity,
                confidence=f.confidence, cwe=f.cwe, owasp=f.owasp, file=f.file,
                line=f.line, column=f.column, code=f.code, message=f.message,
                why=f.why, fix_hint=f.fix_hint, vuln_example=f.vuln_example,
                fix_example=f.fix_example, language=f.language,
                tags=f.tags, references=f.references,
                evidence=[Evidence(**e) for e in f.evidence],
                fingerprint=f.fingerprint,
                verification_state=f.verification_state or "automated",
                verified_by_name=(f.verified_by.full_name if f.verified_by else "") or "",
                verified_at=f.verified_at.isoformat() if f.verified_at else "",
                review_notes=verdict_notes.get(f.id, ""),
            )
        )
    result = ScanResult(files=list(files.values()), duration_ms=scan.duration_ms,
                        rules_evaluated=len(RULES), engine_version=scan.engine_version)
    return result


def result_to_transient_detail(result: ScanResult, target: str) -> ScanDetail:
    """Build a ScanDetail from an in-memory result (no persistence)."""
    c = result.counts
    return ScanDetail(
        id="",
        target=target,
        source_kind="snippet",
        status="complete",
        score=result.score, grade=result.grade, verdict=result.verdict,
        risk_points=result.risk_points,
        n_critical=c["critical"], n_high=c["high"], n_medium=c["medium"],
        n_low=c["low"], n_info=c["info"],
        files_scanned=len(result.scannable_files), lines_scanned=result.total_lines,
        duration_ms=result.duration_ms, engine_version=ENGINE_VERSION,
        created_at=utcnow(),
        findings=[
            FindingOut(
                id=f.uid, rule_id=f.rule_id, title=f.title, severity=f.severity,
                confidence=f.confidence, cwe=f.cwe, owasp=f.owasp, file=f.file,
                language=f.language, line=f.line, column=f.column, code=f.code,
                message=f.message, why=f.why, fix_hint=f.fix_hint,
                fix_example=f.fix_example, vuln_example=f.vuln_example,
                fingerprint=f.fingerprint, status="open", note=None,
                tags=f.tags, references=f.references,
                evidence=[{"line": e.line, "code": e.code, "role": e.role} for e in f.evidence],
            )
            for f in result.findings
        ],
        rule_breakdown=result.rule_breakdown(),
        meta={"persisted": False},
    )


def scan_to_detail(scan: Scan) -> ScanDetail:
    result = rebuild_result(scan)
    files_meta = [
        {
            "file_name": pf.file_name,
            "file_type": pf.file_type,
            "upload_type": pf.upload_type,
            "programming_language": pf.programming_language,
            "file_size": pf.file_size,
            "analysis_status": pf.analysis_status,
            "uploaded_at": pf.uploaded_at.isoformat() if pf.uploaded_at else None,
        }
        for pf in scan.project_files
    ]
    return ScanDetail(
        **ScanSummary.model_validate(scan).model_dump(),
        findings=[FindingOut.from_orm_finding(f) for f in scan.findings],
        rule_breakdown=result.rule_breakdown(),
        meta={"counts": scan.counts, "project_files": files_meta},
    )


def owned_scan(db: Session, scan_id: str, user: User) -> Scan:
    scan = db.get(Scan, scan_id)
    if not scan or (scan.owner_id != user.id and user.role != UserRole.ADMIN):
        raise HTTPException(404, "Scan not found")
    return scan


def owned_project(db: Session, project_id: str, user: User) -> Project:
    """Project lookup with ownership check — closes the project_id IDOR."""
    p = db.get(Project, project_id)
    if not p or (p.owner_id != user.id and user.role != UserRole.ADMIN):
        raise HTTPException(404, "Project not found")
    return p


def accessible_scan(db: Session, scan_id: str, user: User) -> Scan:
    """Owner, admin, or a developer assigned to the scan's project.

    Used by read/analysis routes (view, export, reports, AI, triage);
    destructive routes keep the stricter owner/admin ``owned_scan``.
    """
    scan = db.get(Scan, scan_id)
    if not scan:
        raise HTTPException(404, "Scan not found")
    if scan.owner_id == user.id or user.role == UserRole.ADMIN:
        return scan
    if user.role == UserRole.DEVELOPER and scan.project_id:
        p = db.get(Project, scan.project_id)
        if p is not None and p.assigned_to_id == user.id:
            return scan
    raise HTTPException(404, "Scan not found")


def accessible_project(db: Session, project_id: str, user: User) -> Project:
    """Read access for owners, admins and developers assigned to the project."""
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    if p.owner_id == user.id or user.role == UserRole.ADMIN:
        return p
    if user.role == UserRole.DEVELOPER and p.assigned_to_id == user.id:
        return p
    raise HTTPException(404, "Project not found")


def db_get_language(db: Session, name: str) -> SupportedLanguage | None:
    return db.query(SupportedLanguage).filter(
        func.lower(SupportedLanguage.name) == name.lower()
    ).first()


def _validate_language(db: Session, language: str | None) -> str | None:
    """Reject unknown/disabled languages for explicit selection (PDF M15)."""
    if not language:
        return None
    lang = language.strip().lower()
    if lang not in {l.lower() for l in ENGINE_LANGUAGES}:
        raise HTTPException(400, f"Unsupported language '{language}'")
    row = db_get_language(db, lang)
    if row is not None and not row.enabled:
        raise HTTPException(400, f"Language '{language}' is disabled by an administrator")
    return lang


def log_action(
    db: Session,
    actor: User | None,
    action: str,
    details: str = "",
    request: Request | None = None,
) -> None:
    """Record an entry in system_logs (PDF §4.1.7) — admin monitoring."""
    ip = None
    if request is not None and request.client is not None:
        ip = request.client.host
    db.add(
        SystemLog(
            actor_id=actor.id if actor else None,
            role=actor.role.value if actor else "",
            action=action[:80],
            details=details[:2000],
            ip_address=ip,
        )
    )


def notify(
    db: Session, user_id: str, title: str, message: str, scan_id: str | None = None
) -> None:
    """Queue a system notification (PDF M14). Caller commits."""
    db.add(
        SystemNotification(
            user_id=user_id,
            scan_id=scan_id,
            title=title[:100],
            message=message[:500],
        )
    )


def ticket_out(t: SupportTicket) -> TicketOut:
    out = TicketOut.model_validate(t)
    out.creator_name = t.creator.full_name if t.creator else None
    out.creator_email = t.creator.email if t.creator else None
    out.assigned_to_name = t.assigned_to.full_name if t.assigned_to else None
    out.developer_name = t.developer.full_name if t.developer else None
    return out


def seed_supported_languages() -> None:
    """Idempotently mirror the engine's language registry into supported_languages."""
    db = SessionLocal()
    try:
        existing = {
            l.name.lower() for l in db.query(SupportedLanguage).all()
        }
        for lang in sorted(ENGINE_LANGUAGES):
            if lang.lower() in existing:
                continue
            exts = sorted(e for e, l in EXT_MAP.items() if l.lower() == lang.lower())
            db.add(
                SupportedLanguage(
                    name=lang,
                    file_extensions=",".join(exts)[:255],
                    enabled=True,
                )
            )
        db.commit()
    except IntegrityError:
        db.rollback()  # a concurrent cold start seeded the same rows
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# auth
# --------------------------------------------------------------------------- #
@app.post("/api/auth/register", response_model=TokenOut, status_code=201, tags=["auth"])
def register(payload: RegisterIn, db: Db, request: Request):
    require_real_db()
    if not settings.ALLOW_REGISTRATION:
        raise HTTPException(403, "Registration is disabled")
    if db.query(User).filter(func.lower(User.email) == payload.email.lower()).first():
        raise HTTPException(409, "An account with this email already exists")
    # legal consent is enforced server-side: the checkbox alone (client-side)
    # is never trusted; acceptance is recorded with document versions
    if not payload.accept_terms:
        raise HTTPException(422, "You must accept the Terms of Service and "
                                 "Privacy Policy to create an account.")
    # first user on an empty install becomes the operator so a fresh
    # deployment is manageable; afterwards public registration may only
    # grant user/developer/support (RegisterIn rejects "admin" with 422) —
    # admin accounts are created/promoted exclusively by an existing admin
    first_user = db.query(User).count() == 0
    if first_user:
        chosen_role = UserRole.ADMIN
    else:
        # §17-C: "developer" is an APPLICATION, not a role. The account is
        # created as a plain user with a pending request; only a Super Admin
        # approval activates the Developer role. Support is never
        # self-selectable.
        chosen_role = UserRole.USER
    # e-mail verification is opt-in (REQUIRE_EMAIL_VERIFICATION + SMTP ready);
    # default deployments behave exactly as before
    verify_required = settings.REQUIRE_EMAIL_VERIFICATION and email_ready()
    user = User(
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=chosen_role,
        email_verified=not verify_required,
    )
    developer_pending = chosen_role != UserRole.ADMIN and payload.role == "developer"
    if developer_pending:
        dev = payload.developer or DeveloperProfileIn()
        user.headline = (dev.headline or "").strip()[:200] or None
        user.skills = (dev.skills or "").strip()[:1000] or None
        user.expertise = (dev.expertise or "").strip()[:1000] or None
        user.experience_level = dev.experience_level
        user.portfolio_url = (dev.portfolio_url or "").strip()[:300] or None
        user.linkedin_url = (dev.linkedin_url or "").strip()[:300] or None
        if dev.introduction:
            user.bio = dev.introduction.strip()[:2000]

    db.add(user)
    log_action(db, None, "auth.register",
               f"New account: {user.email} (role {user.role.value})"
               + (" + developer application (pending)" if developer_pending else ""),
               request)
    if developer_pending:
        req = DeveloperRequest(
            user=user, status="pending",
            requested_permissions=_encode_requested_permissions(dev.requested_permissions))
        db.add(req)
        _record_developer_event(db, req, user.id, "submitted",
                                details={"requested_permissions": _parse_requested_permissions(req)})
        notify(db, user.id, "Developer request submitted",
               "Your developer access request is awaiting Super Admin approval. "
               "Developer permissions stay locked until then.")
    db.add(LegalConsent(user=user, terms_version=TERMS_VERSION,
                        privacy_version=PRIVACY_VERSION, consent_method="signup"))
    db.commit()
    db.refresh(user)
    if verify_required:
        from ..security import create_token as _mk
        token = _mk(user.id, "verify", timedelta(hours=24))
        link = f"{_email_origin(request)}/app?verify={token}"
        try:
            from .mail import send_mail
            send_mail(user.email, "Verify your AegisReview email",
                      f"Hello {user.full_name},\n\nConfirm your email address to activate "
                      f"your account:\n\n{link}\n\nThe link expires in 24 hours.\n\n— AegisReview")
        except Exception:  # noqa: BLE001 — resend endpoint is the recovery path
            pass
    return TokenOut(
        access_token=access_token(user), refresh_token=refresh_token(user),
        user=UserOut.model_validate(user),
    )


# --- login failure rate limiting (per process; cleared on success) ---
_login_failures: dict[tuple[str, str], list[float]] = {}
_LOGIN_WINDOW = 60.0
_LOGIN_MAX_FAILURES = 10


def _login_blocked(key: tuple[str, str]) -> bool:
    """True once an (ip, email) pair has exhausted its failure budget.

    Counting runs through aegis.ratelimit: Redis INCR/EXPIRE in production
    (correct across serverless instances), in-memory fallback locally.
    """
    ip, email = key
    return rl.current("login_fail", f"{ip}:{email}", _LOGIN_WINDOW) >= _LOGIN_MAX_FAILURES


def _record_login_failure(key: tuple[str, str]) -> None:
    ip, email = key
    rl.hit("login_fail", f"{ip}:{email}", _LOGIN_MAX_FAILURES, _LOGIN_WINDOW)


def _clear_login_failures(key: tuple[str, str]) -> None:
    ip, email = key
    rl.clear("login_fail", f"{ip}:{email}")


# Bcrypt hash of a throwaway string (not a credential for any account).
# Login verifies against this when the account does not exist or has no
# password hash, so "no such user" takes the same bcrypt time as "wrong
# password" — otherwise response timing enumerates registered emails even
# though the 401 message is identical.
_DUMMY_PASSWORD_HASH = (
    "$2b$12$jw7GqeQQHoQTtgoEbO9bUuaAx3GnoLViDHtGaVnF4j6HtC4xdv2Bi"
)


@app.post("/api/auth/login", response_model=TokenOut, tags=["auth"])
def login(payload: LoginIn, db: Db, request: Request):
    require_real_db()
    _rl_key = (request.client.host if request.client else "unknown", payload.email.lower())
    if _login_blocked(_rl_key):
        raise HTTPException(429, "Too many failed sign-in attempts. Please wait a minute and try again.")
    user = db.query(User).filter(func.lower(User.email) == payload.email.lower()).first()
    _hash_ok = bool(user and user.hashed_password.startswith(("$2a$", "$2b$", "$2y$")))
    password_ok = verify_password(
        payload.password, user.hashed_password if _hash_ok else _DUMMY_PASSWORD_HASH)
    if not user or not password_ok:
        _record_login_failure(_rl_key)
        log_action(db, None, "auth.login_failed",
                   f"Failed login for {payload.email.lower()}", request)
        db.commit()
        raise HTTPException(401, "Incorrect email or password")
    if not user.is_active:
        log_action(db, None, "auth.login_blocked",
                   f"Disabled account login attempt: {user.email}", request)
        db.commit()
        raise HTTPException(403, "This account is disabled")
    if settings.REQUIRE_EMAIL_VERIFICATION and email_ready() and not user.email_verified:
        raise HTTPException(403, "Email not verified. Check your inbox for the "
                                 "verification link, or resend it from the sign-in page.")
    _clear_login_failures(_rl_key)
    log_action(db, user, "auth.login", f"Signed in as {user.email}", request)
    db.commit()
    return TokenOut(
        access_token=access_token(user), refresh_token=refresh_token(user),
        user=UserOut.model_validate(user),
    )


@app.post("/api/auth/refresh", response_model=TokenOut, tags=["auth"])
def refresh(payload: RefreshIn, db: Db):
    data = decode(payload.refresh_token, expect="refresh")
    if not data:
        raise HTTPException(401, "Invalid or expired refresh token")
    user = db.get(User, data["sub"])
    from ..security import _session_valid
    if not user or not user.is_active or not _session_valid(user, data):
        raise HTTPException(401, "Invalid or expired refresh token")
    return TokenOut(
        access_token=access_token(user), refresh_token=refresh_token(user),
        user=UserOut.model_validate(user),
    )


@app.get("/api/auth/me", response_model=UserOut, tags=["auth"])
def me(user: CurrentUser):
    return UserOut.model_validate(user)


@app.patch("/api/auth/profile", response_model=UserOut, tags=["auth"])
def update_profile(payload: ProfileIn, db: Db, user: CurrentUser, request: Request):
    """PDF DFD Developer 4.0 + §17-G — update own profile.

    Ordinary profile fields only; role, approval state and onboarding flag
    are structurally absent from ProfileIn, so a self-change is impossible.
    """
    changed: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changed.append("full_name")
    if payload.phone is not None:
        user.phone = payload.phone.strip() or None
        changed.append("phone")
    if payload.bio is not None:
        user.bio = payload.bio.strip() or None
        changed.append("bio")
    for name in ("display_name", "organization", "country", "profession",
                 "headline", "skills", "expertise", "experience_level",
                 "portfolio_url", "linkedin_url"):
        value = getattr(payload, name)
        if value is not None:
            setattr(user, name, value.strip() or None)
            changed.append(name)
    if payload.avatar is not None:
        avatar = payload.avatar.strip()
        if avatar and not _valid_avatar(avatar):
            raise HTTPException(422, "Avatar must be a data:image/… URL under 256 KB.")
        user.avatar = avatar or None
        changed.append("avatar")
    if changed:
        log_action(db, user, "user.profile_updated",
                   f"Profile fields updated: {', '.join(changed)}", request)
        db.commit()
        db.refresh(user)
    return UserOut.model_validate(user)


def _valid_avatar(avatar: str) -> bool:
    """Inline profile picture: small data-URL images only."""
    if len(avatar) > 300_000:
        return False
    import re as _re
    return bool(_re.match(r"^data:image/(png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=]+$", avatar))


# --------------------------------------------------------------------------- #
# §17 onboarding, sessions, identities, developer application, deletion
# --------------------------------------------------------------------------- #
@app.patch("/api/auth/onboarding", response_model=UserOut, tags=["auth"])
def complete_onboarding(payload: OnboardingIn, db: Db, user: CurrentUser, request: Request):
    """Guided first-time setup (§17-D). Every field optional; saving marks the
    account onboarded so the wizard never blocks the dashboard again."""
    for name in ("display_name", "organization", "country", "profession",
                 "headline", "skills", "expertise", "experience_level",
                 "portfolio_url", "linkedin_url", "bio"):
        value = getattr(payload, name)
        if value is not None:
            setattr(user, name, value.strip() or None)
    if payload.avatar is not None:
        avatar = payload.avatar.strip()
        if avatar and not _valid_avatar(avatar):
            raise HTTPException(422, "Avatar must be a data:image/… URL under 256 KB.")
        user.avatar = avatar or None
    if payload.account_type == "developer" and user.role == UserRole.USER:
        existing = db.query(DeveloperRequest).filter_by(user_id=user.id).first()
        if existing is None or existing.status == "revoked":
            requested = _encode_requested_permissions(payload.requested_permissions)
            if existing is None:
                existing = DeveloperRequest(
                    user_id=user.id, status="pending", requested_permissions=requested)
                db.add(existing)
            else:  # a revoked application may be submitted afresh
                existing.status = "pending"
                existing.note = None
                existing.reviewed_by_id = None
                existing.reviewed_at = None
                existing.requested_permissions = requested
            _record_developer_event(
                db, existing, user.id, "submitted",
                details={"requested_permissions": _parse_requested_permissions(existing)})
            notify(db, user.id, "Developer request submitted",
                   "Your developer access request is awaiting Super Admin approval. "
                   "Developer permissions stay locked until then.")
            log_action(db, user, "developer.request_created",
                       f"Developer application submitted by {user.email} (onboarding)", request)
    if payload.accept_terms:
        # OAuth newcomers accept during first-login onboarding; pre-feature
        # users may renew here after a material document update
        _record_consent(db, user, method="oauth_onboarding")
    user.onboarding_completed = True
    log_action(db, user, "user.onboarding_completed",
               f"Onboarding completed for {user.email}", request)
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@app.post("/api/auth/onboarding/complete", response_model=UserOut, tags=["auth"])
def skip_onboarding(db: Db, user: CurrentUser, request: Request):
    """'Skip for now' — onboarding stays short and never forces data entry."""
    user.onboarding_completed = True
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


def _record_consent(db: Session, user: User, method: str) -> None:
    """Append one consent row (server-side versions; append-only audit)."""
    db.add(LegalConsent(user_id=user.id, terms_version=TERMS_VERSION,
                        privacy_version=PRIVACY_VERSION, consent_method=method))
    log_action(db, user, "legal.consent_recorded",
               f"Accepted Terms v{TERMS_VERSION} + Privacy v{PRIVACY_VERSION} ({method})",
               None)


@app.get("/api/auth/consent", tags=["auth"])
def consent_status(db: Db, user: CurrentUser):
    """Whether the signed-in user has accepted the CURRENT legal versions.

    Existing users registered before consent tracking simply report
    accepted=false (they are never blocked from login); the UI can use this
    to request renewal after a material update."""
    # "accepted" = a row with the CURRENT versions exists (version-match,
    # not latest-row ordering: same-second timestamps make ordering
    # non-deterministic on SQLite)
    latest = (db.query(LegalConsent)
              .filter(LegalConsent.user_id == user.id,
                      LegalConsent.terms_version == TERMS_VERSION,
                      LegalConsent.privacy_version == PRIVACY_VERSION)
              .order_by(LegalConsent.accepted_at.desc())
              .first())
    return {
        "terms_version": TERMS_VERSION,
        "privacy_version": PRIVACY_VERSION,
        "last_updated": LEGAL_LAST_UPDATED,
        "accepted": latest is not None,
        "accepted_at": latest.accepted_at.isoformat() if latest else None,
        "accepted_terms_version": latest.terms_version if latest else None,
    }


@app.post("/api/auth/consent", tags=["auth"])
def accept_consent(db: Db, user: CurrentUser, request: Request):
    """Record acceptance of the CURRENT Terms + Privacy versions for the
    signed-in user (OAuth onboarding and renewals; email signup records
    consent at registration). Method is derived server-side."""
    has_any = db.query(LegalConsent).filter(
        LegalConsent.user_id == user.id).first() is not None
    method = "renewal" if has_any else "oauth_onboarding"
    _record_consent(db, user, method)
    db.commit()
    return {"ok": True, "terms_version": TERMS_VERSION,
            "privacy_version": PRIVACY_VERSION, "consent_method": method}


@app.post("/api/auth/change-password", tags=["auth"])
def change_password(payload: ChangePasswordIn, db: Db, user: CurrentUser, request: Request):
    """§G — change own password; also revokes every earlier session."""
    if not verify_password(payload.current_password, user.hashed_password):
        raise HTTPException(401, "Your current password is incorrect.")
    if payload.current_password == payload.new_password:
        raise HTTPException(422, "The new password must differ from the current one.")
    user.hashed_password = hash_password(payload.new_password)
    user.session_epoch += 1
    log_action(db, user, "auth.password_changed",
               f"Password changed for {user.email} (all sessions revoked)", request)
    db.commit()
    return {"ok": True,
            "detail": "Password updated. Sign in again on your other devices."}


@app.post("/api/auth/logout-all", tags=["auth"])
def logout_all(db: Db, user: CurrentUser, request: Request):
    """§G — revoke every issued session (this one included)."""
    user.session_epoch += 1
    log_action(db, user, "auth.logout_all",
               f"All sessions revoked for {user.email}", request)
    db.commit()
    return {"ok": True, "detail": "Signed out everywhere. Sign in again to continue."}


@app.get("/api/auth/identities", tags=["auth"])
def list_identities(db: Db, user: CurrentUser):
    """Connected Google/GitHub/… accounts for the settings page."""
    return [
        {"provider": i.provider, "linked_at": i.created_at}
        for i in db.query(UserIdentity).filter_by(user_id=user.id).all()
    ]


@app.post("/api/auth/identities/unlink", tags=["auth"])
def unlink_identity(payload: UnlinkIdentityIn, db: Db, user: CurrentUser, request: Request):
    """Unlink a connected provider — only possible while a usable password
    exists, so the account can never be locked out of its last login method."""
    if not user.has_password:
        raise HTTPException(409,
                            "Set a password first — this sign-in is your only way into the account.")
    row = db.query(UserIdentity).filter_by(user_id=user.id, provider=payload.provider).first()
    if row is None:
        raise HTTPException(404, f"No connected {payload.provider} account.")
    db.delete(row)
    log_action(db, user, "auth.identity_unlinked",
               f"Unlinked {payload.provider} from {user.email}", request)
    db.commit()
    return {"ok": True, "detail": f"{payload.provider.capitalize()} account disconnected."}


@app.get("/api/auth/developer-request", tags=["auth"])
def get_developer_request(db: Db, user: CurrentUser):
    """The caller's own developer application (§17-C/D status display)."""
    req = db.query(DeveloperRequest).filter_by(user_id=user.id).first()
    base = {"status": None, "note": None, "created_at": None, "reviewed_at": None,
            "can_resubmit": False, "requested_permissions": None,
            "effective_permissions": sorted(effective_permissions(db, user))}
    if req is None:
        return base
    base.update({
        "status": req.status, "note": req.note, "created_at": req.created_at,
        "reviewed_at": req.reviewed_at,
        "can_resubmit": req.status in ("rejected", "info_required"),
        "requested_permissions": _parse_requested_permissions(req),
    })
    return base


@app.post("/api/auth/developer-request", tags=["auth"])
def create_developer_request(payload: DeveloperProfileIn, db: Db, user: CurrentUser,
                             request: Request):
    """Submit the developer application (used by OAuth onboarding and by
    accounts that skipped it at signup). Plain users only — a Developer
    account does not apply for itself."""
    if user.role != UserRole.USER:
        raise HTTPException(409, "This account already holds a staff or developer role.")
    existing = db.query(DeveloperRequest).filter_by(user_id=user.id).first()
    if existing is not None and existing.status != "revoked":
        raise HTTPException(409, "An application is already on file — check its status.")
    for name in ("headline", "skills", "expertise", "portfolio_url", "linkedin_url"):
        value = getattr(payload, name)
        if value is not None:
            setattr(user, name, value.strip()[:300] or None)
    if payload.introduction:
        user.bio = payload.introduction.strip()[:2000]
    user.experience_level = payload.experience_level
    requested = _encode_requested_permissions(payload.requested_permissions)
    if existing is None:
        existing = DeveloperRequest(user_id=user.id, status="pending",
                                    requested_permissions=requested)
        db.add(existing)
    else:  # a revoked application may be submitted afresh
        existing.status = "pending"
        existing.note = None
        existing.reviewed_by_id = None
        existing.reviewed_at = None
        existing.requested_permissions = requested
    _record_developer_event(
        db, existing, user.id, "submitted",
        details={"requested_permissions": _parse_requested_permissions(existing)})
    notify(db, user.id, "Developer request submitted",
           "Your developer access request is awaiting Super Admin approval. "
           "Developer permissions stay locked until then.")
    log_action(db, user, "developer.request_created",
               f"Developer application submitted by {user.email}", request)
    db.commit()
    return {"ok": True, "status": "pending",
            "detail": "Application submitted. A Super Admin reviews it before "
                      "developer access is activated."}


@app.post("/api/auth/developer-request/resubmit", tags=["auth"])
def resubmit_developer_request(db: Db, user: CurrentUser, request: Request):
    """Rejected / info-required applications may be resubmitted after edits."""
    req = db.query(DeveloperRequest).filter_by(user_id=user.id).first()
    if req is None:
        raise HTTPException(404, "No developer application on file.")
    if req.status not in ("rejected", "info_required"):
        raise HTTPException(409, f"The application is {req.status} — resubmission is not available.")
    req.status = "pending"
    req.note = None
    req.reviewed_by_id = None
    req.reviewed_at = None
    _record_developer_event(db, req, user.id, "resubmitted")
    log_action(db, user, "developer.request_resubmitted",
               f"Developer application resubmitted by {user.email}", request)
    db.commit()
    return {"ok": True, "status": "pending", "detail": "Application resubmitted for review."}


@app.post("/api/account/delete-request", tags=["auth"])
def request_account_deletion(db: Db, user: CurrentUser, request: Request):
    """§G — deletion requests ride the existing support-ticket workflow so an
    admin reviews data/retention implications before any removal."""
    rl.hit("delete_req", user.id, 3, 3600)
    if rl.current("delete_req", user.id, 3600) > 3:
        raise HTTPException(429, "Deletion request already recorded recently.")
    ticket = SupportTicket(
        creator_id=user.id, status=TicketStatus.OPEN,
        category="account_deletion",
        subject="Account deletion request",
        message=(f"{user.email} requests account deletion. Review data/retention "
                 "implications before removing the account."),
    )
    db.add(ticket)
    db.flush()
    db.add(TicketMessage(
        ticket_id=ticket.id, author_id=user.id, author_role=user.role,
        body=f"{user.email} requests account deletion. Review data/retention "
             "implications before removing the account.", is_internal=False,
    ))
    log_action(db, user, "account.delete_request",
               f"Deletion request ticket opened by {user.email}", request)
    db.commit()
    return {"ok": True, "ticket_id": ticket.id,
            "detail": "Deletion request submitted as a support ticket. "
                      "An admin will confirm before any data is removed."}


# --------------------------------------------------------------------------- #
# §17-C Super Admin review of developer applications
# --------------------------------------------------------------------------- #
@app.get("/api/admin/developer-requests", tags=["admin"])
def admin_list_developer_requests(db: Db, _: SuperAdminUser):
    rows = db.query(DeveloperRequest).order_by(DeveloperRequest.created_at.desc()).all()
    out = []
    for req in rows:
        u = req.user
        out.append({
            "id": req.id, "status": req.status, "note": req.note,
            "created_at": req.created_at, "reviewed_at": req.reviewed_at,
            "requested_permissions": _parse_requested_permissions(req),
            "effective_permissions": sorted(effective_permissions(db, u)),
            "user": {
                "id": u.id, "email": u.email, "full_name": u.full_name,
                "headline": u.headline, "skills": u.skills, "expertise": u.expertise,
                "experience_level": u.experience_level, "portfolio_url": u.portfolio_url,
                "linkedin_url": u.linkedin_url, "bio": u.bio,
                "role": u.role.value, "is_active": u.is_active,
                "created_at": u.created_at,
            },
        })
    return out


@app.get("/api/admin/developer-requests/summary", tags=["admin"])
def admin_developer_requests_summary(db: Db, _: SuperAdminUser):
    """Counts for the Developer Management dashboard cards."""
    def _count(status: str) -> int:
        return db.query(DeveloperRequest).filter_by(status=status).count()

    return {
        "total_developers": db.query(User).filter(User.role == UserRole.DEVELOPER).count(),
        "pending_requests": _count("pending"),
        "approved_developers": _count("approved"),
        "rejected_requests": _count("rejected"),
        "suspended_developers": _count("suspended"),
        "info_required_requests": _count("info_required"),
        "revoked_requests": _count("revoked"),
    }


@app.get("/api/admin/developer-requests/{request_id}", tags=["admin"])
def admin_get_developer_request(request_id: str, db: Db, _: SuperAdminUser):
    """One application: profile, requested/effective permissions, history."""
    req = _get_developer_request_or_404(db, request_id)
    u = req.user
    reviewer = db.get(User, req.reviewed_by_id) if req.reviewed_by_id else None
    events = (db.query(DeveloperApprovalEvent)
              .filter_by(request_id=req.id)
              .order_by(DeveloperApprovalEvent.created_at.desc()).all())
    history = []
    for ev in events:
        actor = db.get(User, ev.actor_id) if ev.actor_id else None
        try:
            details = json.loads(ev.details) if ev.details else None
        except (TypeError, ValueError):
            details = None
        history.append({
            "id": ev.id, "action": ev.action, "reason": ev.reason,
            "details": details, "created_at": ev.created_at,
            "actor_id": ev.actor_id,
            "actor_email": actor.email if actor else None,
        })
    return {
        "id": req.id, "status": req.status, "note": req.note,
        "created_at": req.created_at, "reviewed_at": req.reviewed_at,
        "reviewed_by_id": req.reviewed_by_id,
        "reviewed_by": ({"id": reviewer.id, "email": reviewer.email,
                         "full_name": reviewer.full_name} if reviewer else None),
        "requested_permissions": _parse_requested_permissions(req),
        "effective_permissions": sorted(effective_permissions(db, u)),
        "user": {
            "id": u.id, "email": u.email, "full_name": u.full_name,
            "headline": u.headline, "skills": u.skills, "expertise": u.expertise,
            "experience_level": u.experience_level, "portfolio_url": u.portfolio_url,
            "linkedin_url": u.linkedin_url, "bio": u.bio,
            "role": u.role.value, "is_active": u.is_active,
            "created_at": u.created_at, "email_verified": u.email_verified,
        },
        "history": history,
    }


def _validated_permission_subset(values) -> list[str] | None:
    """Validate a requested/selected permission list against the catalog.

    None passes through (no preference → role defaults). Unknown names are
    a 422 — the catalog is server-side truth, never client-asserted.
    """
    if values is None:
        return None
    unknown = sorted({v for v in values if v not in DEVELOPER_PERMISSIONS})
    if unknown:
        raise HTTPException(422, f"Unknown developer permission(s): {', '.join(unknown)}")
    out: list[str] = []
    for v in values:
        if v not in out:
            out.append(v)
    return out


def _parse_requested_permissions(req) -> list[str] | None:
    raw = getattr(req, "requested_permissions", None)
    if not raw:
        return None
    try:
        vals = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(vals, list):
        return None
    parsed = [v for v in vals if isinstance(v, str) and v in DEVELOPER_PERMISSIONS]
    return parsed or None


def _encode_requested_permissions(values) -> str | None:
    validated = _validated_permission_subset(values)
    return json.dumps(validated) if validated is not None else None


def _record_developer_event(db, req, actor_id, action, reason=None, details=None) -> None:
    # Flush first: a just-created application has no id until INSERT
    # (Python-side defaults fire at flush), and the event FK needs it.
    db.flush()
    db.add(DeveloperApprovalEvent(
        request_id=req.id, actor_id=actor_id, action=action,
        reason=((reason or "").strip()[:2000] or None),
        details=json.dumps(details)[:4000] if details is not None else None))


def _apply_developer_permissions(db, user, selected: list[str], actor_id) -> None:
    """Write grant/revoke override rows so the effective catalog set == selected."""
    defaults = set(DEVELOPER_PERMISSIONS)
    want = set(selected)
    existing = {r.permission: r for r in db.query(UserPermission).filter_by(user_id=user.id).all()}
    for perm in DEVELOPER_PERMISSIONS:
        if perm in want and perm not in defaults:
            desired = "grant"
        elif perm not in want and perm in defaults:
            desired = "revoke"
        else:
            desired = None
        row = existing.get(perm)
        if desired is None:
            if row is not None:
                db.delete(row)
        elif row is None:
            db.add(UserPermission(user_id=user.id, permission=perm,
                                  effect=desired, granted_by_id=actor_id))
        elif row.effect != desired:
            row.effect = desired
            row.granted_by_id = actor_id


def _get_developer_request_or_404(db, request_id: str) -> DeveloperRequest:
    req = db.get(DeveloperRequest, request_id)
    if req is None:
        raise HTTPException(404, "Developer application not found.")
    return req


def _is_developer_suspended(db, user_id: str) -> bool:
    req = db.query(DeveloperRequest).filter_by(user_id=user_id).first()
    return req is not None and req.status == "suspended"


def _review_developer_request(db: Session, admin: User, request: Request,
                              request_id: str, action: str, note: str | None,
                              permissions: list[str] | None = None):
    if action not in ("approve", "reject", "info-required"):
        raise HTTPException(422, "Unknown review action.")
    req = _get_developer_request_or_404(db, request_id)
    applicant = req.user
    # Self-review is never allowed, even for a Super Admin: approval state
    # changes only through a *different* trusted server-side actor.
    if admin.id == applicant.id:
        raise HTTPException(403, "You cannot review your own developer application.")
    if action == "approve":
        if applicant.role != UserRole.USER:
            raise HTTPException(409,
                                "Only a plain user account can be approved as Developer.")
        selected = (_validated_permission_subset(permissions)
                    if permissions is not None else list(DEVELOPER_PERMISSIONS))
        applicant.role = UserRole.DEVELOPER
        req.status = "approved"
        _apply_developer_permissions(db, applicant, selected, admin.id)
        _record_developer_event(
            db, req, admin.id, "approved", reason=note,
            details={"permissions": sorted(effective_permissions(db, applicant))})
        notify(db, applicant.id, "Developer access approved",
               "Your developer access has been approved. "
               "Open your Developer workspace to get started.")
        detail = f"Developer APPROVED: {applicant.email} by {admin.email}"
    elif action == "reject":
        req.status = "rejected"
        _record_developer_event(db, req, admin.id, "rejected", reason=note)
        reason_text = (note or "").strip()
        notify(db, applicant.id, "Developer request not approved",
               "Your developer access request was not approved."
               + (f" Reason: {reason_text[:300]}" if reason_text else ""))
        detail = f"Developer REJECTED: {applicant.email} by {admin.email}"
    else:
        req.status = "info_required"
        _record_developer_event(db, req, admin.id, "info_required", reason=note)
        notify(db, applicant.id, "More information needed",
               "A Super Admin needs more detail on your developer application: "
               f"{(note or '')[:300]}")
        detail = f"Developer application → info required: {applicant.email} by {admin.email}"
    req.note = (note or "").strip()[:2000] or None
    req.reviewed_by_id = admin.id
    req.reviewed_at = func.now()
    log_action(db, admin, f"developer.request_{action.replace('-', '_')}", detail, request)
    db.commit()
    db.refresh(req)
    return {"id": req.id, "status": req.status, "note": req.note,
            "user_email": applicant.email, "user_role": applicant.role.value,
            "requested_permissions": _parse_requested_permissions(req),
            "permissions": sorted(effective_permissions(db, applicant))}


@app.post("/api/admin/developer-requests/{request_id}/approve", tags=["admin"])
def admin_approve_developer_request(request_id: str, payload: ApproveDeveloperIn | None = None,
                                    db: Db = None, admin: SuperAdminUser = None,
                                    request: Request = None):
    return _review_developer_request(
        db, admin, request, request_id, "approve",
        payload.note if payload else None,
        permissions=payload.permissions if payload else None)


@app.post("/api/admin/developer-requests/{request_id}/reject", tags=["admin"])
def admin_reject_developer_request(request_id: str, payload: ReviewNoteIn, db: Db,
                                   admin: SuperAdminUser, request: Request):
    return _review_developer_request(db, admin, request, request_id, "reject", payload.note)


@app.post("/api/admin/developer-requests/{request_id}/info-required", tags=["admin"])
def admin_info_required_developer_request(request_id: str, payload: ReviewNoteIn, db: Db,
                                          admin: SuperAdminUser, request: Request):
    if not (payload.note or "").strip():
        raise HTTPException(422, "Describe what additional information you need.")
    return _review_developer_request(db, admin, request, request_id,
                                     "info-required", payload.note)


def _developer_action_guard(db, admin, request_id, allowed_statuses, verb,
                            require_developer_role=False):
    """Load a developer application and enforce state/self-review guards."""
    req = _get_developer_request_or_404(db, request_id)
    applicant = req.user
    if admin.id == applicant.id:
        raise HTTPException(403, f"You cannot {verb} your own developer application.")
    if req.status not in allowed_statuses:
        raise HTTPException(
            409, f"Cannot {verb} a developer application in '{req.status}' state.")
    if require_developer_role and applicant.role != UserRole.DEVELOPER:
        raise HTTPException(409, "This account no longer holds the Developer role.")
    return req, applicant


def _developer_action_result(db, req, applicant) -> dict:
    return {"id": req.id, "status": req.status, "note": req.note,
            "user_email": applicant.email, "user_role": applicant.role.value,
            "permissions": sorted(effective_permissions(db, applicant))}


def _clean_reason(payload) -> str | None:
    raw = getattr(payload, "reason", None) if payload is not None else None
    return (raw or "").strip()[:2000] or None


@app.post("/api/admin/developer-requests/{request_id}/suspend", tags=["admin"])
def admin_suspend_developer(request_id: str, payload: SuspendDeveloperIn | None = None,
                            db: Db = None, admin: SuperAdminUser = None,
                            request: Request = None):
    """Temporarily suspend an approved developer (role kept, access denied)."""
    reason = _clean_reason(payload)
    req, applicant = _developer_action_guard(
        db, admin, request_id, ("approved",), "suspend", require_developer_role=True)
    req.status = "suspended"
    req.note = reason
    req.reviewed_by_id = admin.id
    req.reviewed_at = func.now()
    _record_developer_event(db, req, admin.id, "suspended", reason=reason)
    log_action(db, admin, "developer.suspended",
               f"Developer SUSPENDED: {applicant.email} by {admin.email}", request)
    notify(db, applicant.id, "Developer access suspended",
           "Your developer access has been temporarily suspended."
           + (f" Reason: {reason[:300]}" if reason else ""))
    db.commit()
    return _developer_action_result(db, req, applicant)


@app.post("/api/admin/developer-requests/{request_id}/reactivate", tags=["admin"])
def admin_reactivate_developer(request_id: str, db: Db, admin: SuperAdminUser,
                               request: Request):
    """Restore a suspended developer's access (role + permissions intact)."""
    req, applicant = _developer_action_guard(
        db, admin, request_id, ("suspended",), "reactivate", require_developer_role=True)
    req.status = "approved"
    req.note = None
    req.reviewed_by_id = admin.id
    req.reviewed_at = func.now()
    _record_developer_event(db, req, admin.id, "reactivated")
    log_action(db, admin, "developer.reactivated",
               f"Developer REACTIVATED: {applicant.email} by {admin.email}", request)
    notify(db, applicant.id, "Developer access reactivated",
           "Your developer access has been reactivated.")
    db.commit()
    return _developer_action_result(db, req, applicant)


@app.post("/api/admin/developer-requests/{request_id}/permissions", tags=["admin"])
def admin_set_developer_permissions(request_id: str, payload: DeveloperPermissionsIn,
                                    db: Db, admin: SuperAdminUser, request: Request):
    """Replace an approved developer's granular permission set."""
    req, applicant = _developer_action_guard(
        db, admin, request_id, ("approved",), "change permissions for",
        require_developer_role=True)
    selected = _validated_permission_subset(payload.permissions) or []
    _apply_developer_permissions(db, applicant, selected, admin.id)
    _record_developer_event(
        db, req, admin.id, "permissions_updated", reason=_clean_reason(payload),
        details={"permissions": sorted(effective_permissions(db, applicant))})
    log_action(db, admin, "developer.permissions_updated",
               f"Developer permissions updated: {applicant.email} by {admin.email}", request)
    notify(db, applicant.id, "Developer permissions updated",
           "Your developer permissions were updated by a Super Admin.")
    db.commit()
    return _developer_action_result(db, req, applicant)


@app.post("/api/admin/developer-requests/{request_id}/revoke-permissions", tags=["admin"])
def admin_revoke_developer_permissions(request_id: str,
                                       payload: SuspendDeveloperIn | None = None,
                                       db: Db = None, admin: SuperAdminUser = None,
                                       request: Request = None):
    """Withdraw developer access entirely (back to plain USER; re-appliable)."""
    reason = _clean_reason(payload)
    req, applicant = _developer_action_guard(
        db, admin, request_id, ("approved", "suspended"), "revoke permissions from")
    applicant.role = UserRole.USER
    req.status = "revoked"
    req.note = reason
    req.reviewed_by_id = admin.id
    req.reviewed_at = func.now()
    db.query(UserPermission).filter_by(user_id=applicant.id).delete()
    _record_developer_event(db, req, admin.id, "revoked", reason=reason)
    log_action(db, admin, "developer.permissions_revoked",
               f"Developer permissions REVOKED: {applicant.email} by {admin.email}", request)
    notify(db, applicant.id, "Developer access revoked",
           "Your developer access has been revoked."
           + (f" Reason: {reason[:300]}" if reason else ""))
    db.commit()
    return _developer_action_result(db, req, applicant)

# --------------------------------------------------------------------------- #
# scanning
# --------------------------------------------------------------------------- #
def _client_ip(request: Request | None) -> str:
    if request is not None and request.client is not None:
        return request.client.host
    return "unknown"


async def _read_upload_capped(file: UploadFile, limit_bytes: int) -> bytes:
    """Read an upload, aborting as soon as it exceeds ``limit_bytes``.

    ``await file.read()`` first and measuring afterwards lets a client force
    the server to spool an arbitrarily large body before the 413 is raised.
    Reading in chunks stops at the limit instead.
    """
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit_bytes:
            raise HTTPException(
                413, f"File exceeds the {limit_bytes // (1024 * 1024)} MB limit")
        chunks.append(chunk)
    return b"".join(chunks)


def _extract_zip_safely(data: bytes, dest: Path) -> dict:
    """Extract a user-supplied ZIP under ``dest`` with hard resource bounds.

    Every archive the platform accepts — inline upload, background jobs and
    the unauthenticated CI gate — goes through this one helper so the guards
    cannot drift apart:

    * path containment via ``Path.is_relative_to`` (a ``str.startswith``
      check wrongly admits sibling paths sharing a prefix, e.g.
      ``<dest>_evil/...``);
    * at most ``MAX_ZIP_FILES`` files, ``MAX_REPO_MB`` per file and
      ``MAX_ZIP_EXTRACTED_MB`` decompressed in total (counted on bytes
      actually written, not just the header's claimed sizes);
    * symlink entries are skipped, never created;
    * a corrupt or password-protected archive is a 400, not a 500.

    Returns extraction statistics for caller-facing skipped-file notes.
    """
    dest_root = dest.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    per_file_cap = settings.MAX_REPO_MB * 1024 * 1024
    total_cap = settings.MAX_ZIP_EXTRACTED_MB * 1024 * 1024
    stats: dict = {
        "extracted": 0,
        "skipped_beyond_cap": 0,
        "skipped_oversize": 0,
        "skipped_symlinks": 0,
        "blocked_paths": [],
        "blocked_count": 0,
        "bytes_written": 0,
    }
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise HTTPException(400, "That file is not a valid ZIP archive.") from None
    with zf:
        for member in zf.infolist():
            target = (dest_root / member.filename).resolve()
            if not target.is_relative_to(dest_root):
                stats["blocked_count"] += 1
                if len(stats["blocked_paths"]) < 5:
                    stats["blocked_paths"].append(member.filename)
                continue
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                stats["skipped_symlinks"] += 1
                continue
            if stats["extracted"] >= settings.MAX_ZIP_FILES:
                stats["skipped_beyond_cap"] += 1
                continue
            if member.file_size > per_file_cap or (
                stats["bytes_written"] + member.file_size > total_cap
            ):
                stats["skipped_oversize"] += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            try:
                with zf.open(member) as src, open(target, "wb") as dst:
                    while True:
                        chunk = src.read(256 * 1024)
                        if not chunk:
                            break
                        written += len(chunk)
                        if written > per_file_cap or (
                            stats["bytes_written"] + written > total_cap
                        ):
                            dst.close()
                            target.unlink(missing_ok=True)
                            raise _ZipMemberTooLarge
                        dst.write(chunk)
            except _ZipMemberTooLarge:
                stats["skipped_oversize"] += 1
                continue
            except (RuntimeError, zipfile.BadZipFile):
                # Encrypted member or CRC failure mid-archive: the upload is
                # malformed, not a server fault.
                target.unlink(missing_ok=True)
                raise HTTPException(
                    400, "That ZIP archive could not be read (corrupt or encrypted).") from None
            stats["bytes_written"] += written
            stats["extracted"] += 1
    return stats


class _ZipMemberTooLarge(Exception):
    """Internal control flow for _extract_zip_safely's streaming size check."""


# Snippet scanning is free compute; anonymous callers get a bounded hourly
# budget per IP and signed-in users a larger one per account.
_SNIPPET_ANON_HOURLY_LIMIT = 120
_SNIPPET_USER_HOURLY_LIMIT = 300
# The CI gate is intentionally unauthenticated (stateless: it scans only the
# bytes supplied and persists nothing), so its budget is per-IP like the
# login throttle. Limits, not auth, are what bound its resource use.
_CI_GATE_HOURLY_LIMIT = 60


def _throttle_snippet(request: Request | None, user: User | None) -> None:
    if user is not None:
        key, limit = f"user:{user.id}", _SNIPPET_USER_HOURLY_LIMIT
    else:
        key, limit = f"ip:{_client_ip(request)}", _SNIPPET_ANON_HOURLY_LIMIT
    if not rl.hit("snippet_scan", key, limit, 3600):
        raise HTTPException(
            429, f"Snippet scan limit reached ({limit}/hour). Try again later.")


@app.post("/api/scans/snippet", response_model=ScanDetail, tags=["scans"])
def scan_snippet(payload: SnippetIn, db: Db, user: OptionalUser, request: Request):
    """Scan a code snippet. Works without auth (ephemeral demo scans go to a guest user)."""
    _throttle_snippet(request, user)
    clean = payload.code[:400_000]
    name = payload.filename or "snippet.py"
    language = _validate_language(db, payload.language)
    project_id = None
    if user is not None and payload.project_id:
        # ownership check: never attach a scan to someone else's project
        owned_project(db, payload.project_id, user)
        project_id = payload.project_id
    report = analyze_source(clean, name, language)
    result = ScanResult(files=[report], duration_ms=0, rules_evaluated=len(RULES),
                        engine_version=ENGINE_VERSION)
    if user is None:
        # anonymous: return the report without writing anything
        return result_to_transient_detail(result, name)
    scan = persist_scan(db, result, target=name, kind="snippet",
                        owner=user, project_id=project_id)
    return scan_to_detail(scan)


@app.post("/api/scans/upload", response_model=ScanDetail, tags=["scans"])
async def scan_upload(
    db: Db,
    user: CurrentUser,
    request: Request,
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    language: str | None = Form(default=None),
):
    """Upload a single file or a .zip archive of a project.

    ``language`` optionally forces detection for single-file uploads (PDF M15:
    users select a supported language). ZIP archives are multi-language and
    always auto-detected per file.
    """
    selected_language = _validate_language(db, language)
    if project_id:
        owned_project(db, project_id, user)

    is_zip = (file.filename or "").lower().endswith(".zip")
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024 * (10 if is_zip else 1)
    data = await _read_upload_capped(file, limit)

    name = (file.filename or "upload.txt").split("/")[-1]
    upload_type = "file"
    skipped_notes: list[str] = []
    if name.lower().endswith(".zip"):
        upload_type = "zip"
        tmp = Path(tempfile.mkdtemp(prefix="aegis_"))
        try:
            # Bounded extraction (path containment, file-count, per-file and
            # total decompressed caps, symlink rejection) lives in the shared
            # helper. Nested archives are never extracted (the engine treats
            # .zip/.gz/.tar as binary).
            guard = _extract_zip_safely(data, tmp)
            result = scan_path(tmp, include_tests=False)
            kind, target_name = "archive", name
            if guard["skipped_beyond_cap"]:
                skipped_notes.append(
                    f"{guard['skipped_beyond_cap']} file(s) beyond the "
                    f"{settings.MAX_ZIP_FILES}-file archive limit")
            if guard["skipped_oversize"]:
                skipped_notes.append(
                    f"{guard['skipped_oversize']} file(s) skipped by the "
                    f"per-file/total extracted-size limits")
            for slip in guard["blocked_paths"]:
                skipped_notes.append(f"zip-slip path rejected: {slip}")
            if guard["blocked_count"] or guard["skipped_beyond_cap"] or guard["skipped_oversize"]:
                log_action(db, user, "scan.upload_guard",
                           f"ZIP guard on {name}: {guard['blocked_count']} zip-slip "
                           f"path(s) rejected, {guard['skipped_beyond_cap']} file(s) "
                           f"beyond the archive limit, {guard['skipped_oversize']} "
                           f"oversize file(s) skipped", request)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        report = analyze_source(text, name, selected_language)
        result = ScanResult(files=[report], rules_evaluated=len(RULES), engine_version=ENGINE_VERSION)
        kind, target_name = "upload", name

    scan = persist_scan(db, result, target=target_name, kind=kind, owner=user, project_id=project_id)

    # PDF §4.1.10 project_files: retain upload metadata (payload itself is
    # analysed in temp storage and discarded)
    languages_seen = sorted({f.language for f in result.scannable_files if f.language != "unknown"})
    db.add(
        ProjectFile(
            scan_id=scan.id,
            project_id=project_id,
            user_id=user.id,
            file_name=name[:255],
            file_type=Path(name).suffix.lower()[:100],
            programming_language=(selected_language or ",".join(languages_seen))[:100] or None,
            file_size=len(data),
            upload_type=upload_type,
            analysis_status="complete",
        )
    )
    log_action(db, user, "scan.upload",
               f"{upload_type} upload {name}: score {scan.score}/100", request)
    db.commit()
    detail = scan_to_detail(scan)
    if skipped_notes:
        # Guard notes are not persisted with the scan (findings only), so
        # surface them on this immediate response instead of dropping them.
        detail.meta["skipped_files"] = skipped_notes
    return detail


# Cloning is the one expensive operation we expose, so cap it per user.
_REPO_HOURLY_LIMIT = 10
_repo_calls: dict[str, list[float]] = {}


def _throttle_repo(user_id: str) -> None:
    if not rl.hit("repo_scan", user_id, _REPO_HOURLY_LIMIT, 3600):
        raise HTTPException(
            429,
            f"Repository scan limit reached ({_REPO_HOURLY_LIMIT}/hour). Try again later.",
        )


@app.post("/api/scans/repo", response_model=ScanDetail, tags=["scans"])
def scan_repo(payload: RepoScanIn, db: Db, user: CurrentUser, request: Request):
    """Shallow-clone a public repository from an allowlisted forge and analyse it."""
    _throttle_repo(user.id)
    if payload.project_id:
        owned_project(db, payload.project_id, user)
    try:
        info = repofetch.clone(payload.url)
    except repofetch.RepoError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        result = scan_path(
            info.path, include_tests=payload.include_tests, include_docs=False
        )
        scan = persist_scan(
            db, result, target=info.label, kind="repo", owner=user,
            project_id=payload.project_id,
        )
        log_action(db, user, "scan.repo",
                   f"Repository scan {info.label}: score {scan.score}/100", request)
        db.commit()
        detail = scan_to_detail(scan)
        detail.meta = {
            **(detail.meta or {}),
            "repo": {
                "url": info.url,
                "host": info.host,
                "owner": info.owner,
                "name": info.name,
                "size_mb": info.size_mb,
                "files_in_clone": info.files,
            },
        }
        return detail
    finally:
        repofetch.cleanup(info)


@app.get("/api/scans", response_model=list[ScanSummary], tags=["scans"])
def list_scans(db: Db, user: CurrentUser, project_id: str | None = None, limit: int = 50):
    conds = [Scan.owner_id == user.id]
    if user.role == UserRole.DEVELOPER:
        # developers also see scans of the projects assigned to them
        conds.append(Scan.project_id.in_(
            db.query(Project.id)
            .filter(Project.assigned_to_id == user.id)
            .scalar_subquery()
        ))
    q = db.query(Scan).filter(or_(*conds))
    if project_id:
        q = q.filter(Scan.project_id == project_id)
    return [ScanSummary.model_validate(s) for s in q.order_by(Scan.created_at.desc()).limit(limit)]


@app.get("/api/findings", response_model=list[FindingLiteOut], tags=["scans"])
def list_findings(db: Db, user: CurrentUser, limit: int = 200,
                  severity: str | None = None):
    """Cross-scan findings list for the Findings page — one query.

    The page previously fetched 30 scan summaries plus up to 8 full
    ``ScanDetail`` payloads (each carrying every finding, metadata and
    rule breakdown) just to render 120 list rows. This endpoint returns
    the lite columns the list needs across the user's scans in a single
    grouped query. Access follows the same rules as scans: owners see
    their scans; developers additionally see scans of assigned projects.
    """
    conds = [Scan.owner_id == user.id]
    if user.role == UserRole.DEVELOPER:
        conds.append(Scan.project_id.in_(
            db.query(Project.id)
            .filter(Project.assigned_to_id == user.id)
            .scalar_subquery()
        ))
    q = db.query(Finding, Scan.target.label("scan_target")) \
        .join(Scan, Finding.scan_id == Scan.id).filter(or_(*conds))
    if severity:
        q = q.filter(Finding.severity == severity)
    limit = max(1, min(limit, 500))
    rows = (q.with_entities(Finding, Scan.target.label("scan_target"))
            .order_by(Scan.created_at.desc()).limit(limit).all())
    return [
        FindingLiteOut(
            id=f.id, scan_id=f.scan_id, scan_target=target, rule_id=f.rule_id,
            title=f.title, severity=f.severity, confidence=f.confidence,
            cwe=f.cwe, file=f.file, language=f.language, line=f.line,
            status=f.status, verification_state=f.verification_state or "automated",
        )
        for f, target in rows
    ]


@app.get("/api/scans/{scan_id}", response_model=ScanDetail, tags=["scans"])
def get_scan(scan_id: str, db: Db, user: CurrentUser):
    return scan_to_detail(accessible_scan(db, scan_id, user))


@app.delete("/api/scans/{scan_id}", status_code=204, tags=["scans"])
def delete_scan(scan_id: str, db: Db, user: CurrentUser):
    scan = owned_scan(db, scan_id, user)
    db.delete(scan)
    db.commit()


@app.patch("/api/findings/{finding_id}", tags=["scans"])
def triage_finding(finding_id: str, payload: TriageIn, db: Db, user: CurrentUser):
    f = db.get(Finding, finding_id)
    if not f:
        raise HTTPException(404, "Finding not found")
    scan = f.scan
    allowed = scan.owner_id == user.id or user.role == UserRole.ADMIN
    if not allowed and user.role == UserRole.DEVELOPER and scan.project_id:
        proj = db.get(Project, scan.project_id)
        allowed = proj is not None and proj.assigned_to_id == user.id
    if not allowed:
        raise HTTPException(404, "Finding not found")
    if payload.status is not None:
        f.status = payload.status
    if payload.note is not None:
        f.note = payload.note
    db.commit()
    return {"ok": True, "status": f.status, "note": f.note}


@app.get("/api/scans/{scan_id}/export", tags=["scans"])
def export_scan(scan_id: str, db: Db, user: CurrentUser, fmt: str = Query("html")):
    scan = accessible_scan(db, scan_id, user)
    if fmt not in ("html", "json", "markdown", "md", "sarif", "pdf"):
        raise HTTPException(400, "Unsupported format — use html, json, markdown, sarif or pdf")
    return _report_response(db, scan, user, fmt)


# --------------------------------------------------------------------------- #
# CI gate
# --------------------------------------------------------------------------- #
@app.post("/api/ci/gate", tags=["ci"])
async def ci_gate(
    db: Db,
    request: Request,
    file: UploadFile = File(...),
    max_critical: int = Form(0),
    max_high: int = Form(0),
    max_medium: int = Form(10),
    min_score: int = Form(0),
):
    """Scan an uploaded file/archive and return a pass/fail decision (HTTP 409 on fail).

    Stateless and unauthenticated by design (a CI runner POSTs the artifact
    bytes and gets only that scan's verdict back; nothing is persisted), so
    abuse is bounded by resource limits instead: a per-IP hourly budget, a
    capped upload read, and the shared bounded ZIP extractor.
    """
    if not rl.hit("ci_gate", f"ip:{_client_ip(request)}", _CI_GATE_HOURLY_LIMIT, 3600):
        raise HTTPException(
            429, f"CI gate limit reached ({_CI_GATE_HOURLY_LIMIT}/hour per IP).")
    is_zip = (file.filename or "").lower().endswith(".zip")
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024 * (10 if is_zip else 1)
    data = await _read_upload_capped(file, limit)
    name = (file.filename or "ci.bin").split("/")[-1]
    if name.lower().endswith(".zip"):
        tmp = Path(tempfile.mkdtemp(prefix="aegis_ci_"))
        try:
            _extract_zip_safely(data, tmp)
            result = scan_path(tmp, include_tests=False)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    else:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        result = ScanResult(files=[analyze_source(text, name)], rules_evaluated=len(RULES))

    policy = Policy(max_critical=max_critical, max_high=max_high,
                    max_medium=max_medium, min_score=min_score)
    ok, reasons = policy.evaluate(result)
    body = {
        "passed": ok,
        "reasons": reasons,
        "summary": result.summary(),
        "policy": policy.to_dict(),
        "top_risks": [
            {"rule_id": f.rule_id, "title": f.title, "severity": f.severity,
             "file": f.file, "line": f.line}
            for f in result.top_risks(5)
        ],
        "sarif": None,
    }
    return JSONResponse(body, status_code=200 if ok else 409)


# --------------------------------------------------------------------------- #
# projects
# --------------------------------------------------------------------------- #
def _project_out(db: Session, p: Project, names: dict[str, str] | None = None,
                 pre: dict[str, dict] | None = None) -> ProjectOut:
    """Serialize one project. ``pre`` carries per-project aggregates computed
    once for a whole list (scan_count / open_findings / latest score+grade);
    when absent — single-project callers — the three scalar queries run here
    exactly as before."""
    if pre is not None:
        agg = pre.get(p.id, {})
        latest_score, latest_grade = agg.get("latest", (None, None))
        scan_count = agg.get("scan_count", 0)
        open_findings = agg.get("open_findings", 0)
    else:
        latest = db.query(Scan).filter(Scan.project_id == p.id).order_by(Scan.created_at.desc()).first()
        latest_score, latest_grade = (latest.score, latest.grade) if latest else (None, None)
        scan_count = db.query(func.count(Scan.id)).filter(Scan.project_id == p.id).scalar() or 0
        open_findings = (
            db.query(func.count(Finding.id)).join(Scan)
            .filter(Scan.project_id == p.id, Finding.status == "open").scalar() or 0
        )
    item = ProjectOut.model_validate(p)
    item.latest_score = latest_score
    item.latest_grade = latest_grade
    item.scan_count = scan_count
    item.open_findings = open_findings
    if p.assigned_to_id:
        if names is None:
            u = db.get(User, p.assigned_to_id)
            names = {p.assigned_to_id: u.full_name} if u else {}
        item.assigned_to_name = names.get(p.assigned_to_id)
    return item


def _project_aggregates(db: Session, ids: set[str]) -> dict[str, dict]:
    """Three grouped queries covering a whole project list — replaces the
    3-per-project scalar queries (the measured list endpoint issued
    3N+1 queries; this issues 3 regardless of N)."""
    if not ids:
        return {}
    pre: dict[str, dict] = {pid: {} for pid in ids}
    counts = dict(
        db.query(Scan.project_id, func.count(Scan.id))
        .filter(Scan.project_id.in_(ids)).group_by(Scan.project_id).all()
    )
    opens = dict(
        db.query(Scan.project_id, func.count(Finding.id))
        .join(Scan, Finding.scan_id == Scan.id)
        .filter(Scan.project_id.in_(ids), Finding.status == "open")
        .group_by(Scan.project_id).all()
    )
    maxq = (
        db.query(Scan.project_id, func.max(Scan.created_at).label("mx"))
        .filter(Scan.project_id.in_(ids)).group_by(Scan.project_id).subquery()
    )
    latest_rows = (
        db.query(Scan.project_id, Scan.score, Scan.grade)
        .join(maxq, and_(Scan.project_id == maxq.c.project_id,
                         Scan.created_at == maxq.c.mx)).all()
    )
    latest: dict[str, tuple] = {}
    for pid, score, grade in latest_rows:
        latest.setdefault(pid, (score, grade))
    for pid in ids:
        pre[pid] = {"scan_count": counts.get(pid, 0),
                    "open_findings": opens.get(pid, 0),
                    "latest": latest.get(pid, (None, None))}
    return pre


@app.get("/api/projects", response_model=list[ProjectOut], tags=["projects"])
def list_projects(db: Db, user: CurrentUser):
    q = db.query(Project)
    if user.role == UserRole.DEVELOPER:
        # developers see their own projects plus projects assigned to them
        q = q.filter(or_(Project.owner_id == user.id, Project.assigned_to_id == user.id))
    else:
        q = q.filter(Project.owner_id == user.id)
    projects = q.order_by(Project.created_at.desc()).all()
    ids = {p.assigned_to_id for p in projects if p.assigned_to_id}
    names: dict[str, str] = {}
    if ids:
        names = dict(db.query(User.id, User.full_name).filter(User.id.in_(ids)).all())
    pre = _project_aggregates(db, {p.id for p in projects})
    return [_project_out(db, p, names, pre) for p in projects]


@app.post("/api/projects", response_model=ProjectOut, status_code=201, tags=["projects"])
def create_project(payload: ProjectIn, db: Db, user: CurrentUser):
    slug = slugify(payload.name)
    if db.query(Project).filter(Project.owner_id == user.id, Project.slug == slug).first():
        raise HTTPException(409, "You already have a project with that name")
    p = Project(name=payload.name.strip(), slug=slug,
                description=payload.description, language=payload.language, owner_id=user.id)
    db.add(p)
    db.commit()
    db.refresh(p)
    return ProjectOut.model_validate(p)


@app.delete("/api/projects/{project_id}", status_code=204, tags=["projects"])
def delete_project(project_id: str, db: Db, user: CurrentUser, request: Request):
    p = owned_project(db, project_id, user)
    log_action(db, user, "project.deleted", f"Deleted project {p.name}", request)
    db.delete(p)
    db.commit()


@app.get("/api/projects/{project_id}/health", response_model=list[HealthScoreOut], tags=["projects"])
def project_health(project_id: str, db: Db, user: CurrentUser):
    """PDF M11: project health score history (one row per analysis)."""
    accessible_project(db, project_id, user)
    rows = (
        db.query(ProjectHealthScore)
        .filter(ProjectHealthScore.project_id == project_id)
        .order_by(ProjectHealthScore.computed_at.desc())
        .limit(100)
        .all()
    )
    return [HealthScoreOut.model_validate(r) for r in rows]


# --------------------------------------------------------------------------- #
# reports (PDF M13 — generate + history; downloads reuse the export pipeline)
# --------------------------------------------------------------------------- #
def _report_response(db: Session, scan: Scan, user: User, fmt: str) -> Response:
    content, media = export_report(rebuild_result(scan), fmt, title=f"AegisReview — {scan.target}")
    ext = {"sarif": "sarif", "json": "json", "markdown": "md", "md": "md", "pdf": "pdf"}.get(fmt, "html")
    db.add(
        Report(
            scan_id=scan.id, user_id=user.id,
            title=f"Report — {scan.target}"[:255], format=ext if ext != "md" else "markdown",
        )
    )
    db.commit()
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="aegis-{scan.id[:8]}.{ext}"'},
    )


@app.post("/api/scans/{scan_id}/reports", tags=["reports"])
def generate_report(scan_id: str, payload: ReportIn, db: Db, user: CurrentUser, request: Request):
    scan = accessible_scan(db, scan_id, user)
    resp = _report_response(db, scan, user, payload.format)
    log_action(db, user, "report.generated",
               f"{payload.format} report for {scan.target}", request)
    db.commit()
    return resp


@app.get("/api/reports", response_model=list[ReportOut], tags=["reports"])
def list_reports(db: Db, user: CurrentUser):
    rows = (
        db.query(Report)
        .filter(Report.user_id == user.id)
        .order_by(Report.created_at.desc())
        .limit(100)
        .all()
    )
    return [ReportOut.model_validate(r) for r in rows]


@app.get("/api/reports/{report_id}", tags=["reports"])
def download_report(report_id: str, db: Db, user: CurrentUser):
    r = db.get(Report, report_id)
    if not r or (r.user_id != user.id and user.role != UserRole.ADMIN):
        raise HTTPException(404, "Report not found")
    scan = accessible_scan(db, r.scan_id, user)
    content, media = export_report(rebuild_result(scan), r.format, title=f"AegisReview — {scan.target}")
    ext = "md" if r.format == "markdown" else r.format
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="aegis-report-{r.id[:8]}.{ext}"'},
    )


# --------------------------------------------------------------------------- #
# support tickets (PDF M4 — DFD Level 1 Support; statuses per §4.1.6)
# --------------------------------------------------------------------------- #
def _visible_ticket(db: Session, ticket_id: str, user: User) -> SupportTicket:
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    if user.role in (UserRole.ADMIN, UserRole.SUPPORT):
        return t
    if t.creator_id == user.id:
        return t
    if user.role == UserRole.DEVELOPER and t.assigned_to_id == user.id:
        return t
    # never leak existence of other users' tickets
    raise HTTPException(404, "Ticket not found")


@app.post("/api/tickets", response_model=TicketOut, status_code=201, tags=["tickets"])
def create_ticket(payload: TicketIn, db: Db, user: CurrentUser, request: Request):
    # BYOK workflow: a ticket can be categorised (e.g. invalid_api_key) and can
    # carry the provider + sanitized error category the user is reporting.
    # Free-text is sanitized so a pasted API key never reaches a ticket body.
    t = SupportTicket(
        creator_id=user.id,
        subject=byok_service.sanitize(payload.subject.strip(), 255),
        message=byok_service.sanitize(payload.message.strip(), 5000),
        category=payload.category,
        provider=payload.provider,
        error_category=payload.error_category,
    )
    db.add(t)
    db.flush()
    # PDF DFD: users/admins raise tickets → support staff are notified
    supporters = (
        db.query(User)
        .filter(User.role.in_([UserRole.SUPPORT, UserRole.ADMIN]), User.is_active.is_(True))
        .all()
    )
    for s in supporters:
        if s.id != user.id:
            notify(db, s.id, "New support ticket", t.subject)
    log_action(db, user, "ticket.created", f"Ticket: {t.subject}", request)
    db.commit()
    db.refresh(t)
    return ticket_out(t)


@app.get("/api/tickets", response_model=list[TicketOut], tags=["tickets"])
def list_tickets(db: Db, user: CurrentUser):
    q = db.query(SupportTicket)
    if user.role in (UserRole.ADMIN, UserRole.SUPPORT):
        pass  # support sees the queue
    elif user.role == UserRole.DEVELOPER:
        q = q.filter(
            (SupportTicket.creator_id == user.id)
            | (SupportTicket.assigned_to_id == user.id)
        )
    else:
        q = q.filter(SupportTicket.creator_id == user.id)
    rows = q.order_by(SupportTicket.created_at.desc()).limit(200).all()
    return [ticket_out(t) for t in rows]


@app.get("/api/tickets/{ticket_id}", response_model=TicketOut, tags=["tickets"])
def get_ticket(ticket_id: str, db: Db, user: CurrentUser):
    return ticket_out(_visible_ticket(db, ticket_id, user))


@app.post("/api/tickets/{ticket_id}/respond", response_model=TicketOut, tags=["tickets"])
def respond_ticket(ticket_id: str, payload: TicketRespondIn, db: Db,
                   user: SupportUser, request: Request):
    """PDF DFD Support 4.0 — Send Response (status → responded)."""
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    if t.status == TicketStatus.CLOSED:
        raise HTTPException(409, "This ticket is closed")
    t.response = payload.response.strip()
    t.status = TicketStatus.RESPONDED
    if t.assigned_to_id is None:
        t.assigned_to_id = user.id
    notify(db, t.creator_id, "Ticket responded",
           f"'{t.subject}' — the support team replied", scan_id=None)
    log_action(db, user, "ticket.responded", f"Ticket: {t.subject}", request)
    db.commit()
    db.refresh(t)
    return ticket_out(t)


@app.patch("/api/tickets/{ticket_id}/status", response_model=TicketOut, tags=["tickets"])
def update_ticket_status(ticket_id: str, payload: TicketStatusIn, db: Db,
                         user: SupportUser, request: Request):
    """PDF DFD Support 3.0/5.0 — set status (open, responded, forwarded, closed)."""
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    new_status = TicketStatus(payload.status)
    old = t.status
    t.status = new_status
    if new_status == TicketStatus.FORWARDED and t.assigned_to_id is None:
        t.assigned_to_id = user.id
    if old != new_status:
        notify(db, t.creator_id, "Ticket status changed",
               f"'{t.subject}' → {new_status.value}")
        log_action(db, user, "ticket.status",
                   f"Ticket '{t.subject}': {old.value} → {new_status.value}", request)
        db.commit()
        db.refresh(t)
    return ticket_out(t)




# --------------------------------------------------------------------------- #
# background scan jobs (Redis queue + worker; DB is the source of truth)
# --------------------------------------------------------------------------- #
@app.get("/api/jobs/status", tags=["jobs"])
def jobs_enabled_status():
    """Whether background jobs are enabled on this deployment.

    The SPA reads this once and switches the upload flow between the queued
    path (POST /api/scans/jobs + polling) and inline scanning — no fake
    progress bars, ever.
    """
    return {
        "background_jobs": jobs_queue.enabled(),
        "queue": jobs_queue.queue_depths() if jobs_queue.enabled() else None,
    }


@app.post("/api/scans/jobs", status_code=202, tags=["jobs"])
async def scan_upload_job(
    db: Db,
    user: CurrentUser,
    request: Request,
    file: UploadFile = File(...),
    project_id: str | None = Form(default=None),
    include_tests: bool = Form(default=False),
):
    """Queue a ZIP upload for background scanning (master-prompt §D workflow).

    1. validate + safely extract the archive (same guards as inline upload);
    2. store the artifact under JOBS_DATA_DIR (deleted after completion);
    3. persist a ``scan_jobs`` row (database = source of truth);
    4. push the job onto the Redis queue for a worker.

    Returns 202 with the job id; progress via ``GET /api/jobs/{id}``.
    """
    if not jobs_queue.enabled():
        raise HTTPException(409, "Background jobs are not enabled on this deployment.")
    if project_id:
        owned_project(db, project_id, user)
    name = (file.filename or "upload.zip").split("/")[-1]
    if not name.lower().endswith(".zip"):
        raise HTTPException(422, "Background scanning accepts .zip project archives only.")
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024 * 10
    data = await _read_upload_capped(file, limit)
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise HTTPException(400, "That file is not a valid ZIP archive.")

    import json as _json
    job = ScanJob(
        kind="upload_zip", status="queued", owner_id=user.id, project_id=project_id,
        target=name, payload=_json.dumps({"include_tests": include_tests}),
        max_attempts=settings.JOB_MAX_ATTEMPTS,
    )
    db.add(job)
    db.commit()

    # extract under the job's own artifact directory (worker reads it later)
    # through the same bounded extractor as the inline paths — the worker
    # must never inherit an archive that was extracted without caps.
    artifact_root = jobs_queue.data_dir() / job.id
    guard = _extract_zip_safely(data, artifact_root)
    if guard["extracted"] == 0:
        db.delete(job)
        db.commit()
        shutil.rmtree(artifact_root, ignore_errors=True)
        raise HTTPException(400, "The archive contains no scannable files.")

    job.artifact_path = str(artifact_root)
    db.commit()
    jobs_queue.enqueue(db, job)
    log_action(db, user, "scan.job_queued", f"Queued background scan of {name}", request)
    db.commit()
    return jobs_queue.job_out(job)


@app.get("/api/jobs", tags=["jobs"])
def list_my_jobs(db: Db, user: CurrentUser):
    """The caller's background jobs, newest first (users see only their own)."""
    rows = (
        db.query(ScanJob)
        .filter(ScanJob.owner_id == user.id)
        .order_by(ScanJob.created_at.desc())
        .limit(50)
        .all()
    )
    return {"jobs": [jobs_queue.job_out(j) for j in rows]}


@app.get("/api/jobs/{job_id}", tags=["jobs"])
def get_scan_job(job_id: str, db: Db, user: CurrentUser):
    """Job status. Owner or platform admin; strangers get 404 (existence hidden)."""
    job = db.get(ScanJob, job_id)
    if job is None or (job.owner_id != user.id and user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN)):
        raise HTTPException(404, "Job not found")
    out = jobs_queue.job_out(job)
    out["heartbeat_age_s"] = (
        max(0, int(utcnow().timestamp() - job.heartbeat_at.timestamp()))
        if job.heartbeat_at else None
    )
    return out


@app.get("/api/metrics", tags=["meta"])
def prometheus_metrics(user: CurrentUser):
    """Prometheus exposition format (admin-scoped — scrape with a token).

    Counters and latency histograms for HTTP requests, background jobs and
    AI outcomes. Labels carry route templates only, never URLs or payloads.
    """
    if user.role not in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        raise HTTPException(403, "Metrics are available to platform administrators only.")
    return Response(app_metrics.render(), media_type="text/plain; version=0.0.4")


# --------------------------------------------------------------------------- #
# versioned customer API (/api/v1) — API-key or JWT auth, usage-tracked
# --------------------------------------------------------------------------- #
_API_KEY_HOURLY_LIMIT = 100
_api_key_calls: dict[str, list[float]] = {}


def _hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def _authenticate_v1(request: Request, db: Db) -> tuple[User, ApiKey | None]:
    """Resolve the caller for /api/v1: API key (X-API-Key header or
    `Authorization: Bearer ar_live_...`) or a normal JWT bearer token.
    Returns (user, key|None); updates usage counters for key callers."""
    raw = (request.headers.get("X-API-Key") or "").strip()
    if not raw:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth.split(" ", 1)[1].strip()
            if token.startswith("ar_live_"):
                raw = token
            else:
                payload = decode(token)
                user = db.get(User, payload.get("sub", "")) if payload else None
                if user is None or not user.is_active:
                    raise HTTPException(401, "Invalid or expired token")
                return user, None
    if not raw:
        raise HTTPException(401, "Missing API key (X-API-Key header) or Authorization token")
    key = db.query(ApiKey).filter(ApiKey.key_hash == _hash_api_key(raw)).first()
    if key is None or key.revoked:
        raise HTTPException(401, "Invalid API key")
    user = db.get(User, key.user_id)
    if user is None or not user.is_active:
        raise HTTPException(401, "Invalid API key")
    key.usage_count = (key.usage_count or 0) + 1
    key.last_used_at = datetime.now(timezone.utc)
    db.commit()
    return user, key


def _throttle_v1(user: User, key: ApiKey | None) -> None:
    """Per-credential hourly cap on scan creation (expensive operations)."""
    throttle_key = key.id if key is not None else f"jwt:{user.id}"
    if not rl.hit("v1_scan", throttle_key, _API_KEY_HOURLY_LIMIT, 3600):
        raise HTTPException(
            429, f"API hourly limit reached ({_API_KEY_HOURLY_LIMIT}/hour) for this credential."
        )


def _log_v1(db, user, key, request, action, scan_id=None, status=200) -> None:
    """Record one authenticated /api/v1 call for usage history/analytics."""
    try:
        db.add(
            ApiRequestLog(
                user_id=user.id,
                api_key_id=key.id if key is not None else None,
                key_prefix=key.key_prefix if key is not None else None,
                method=request.method,
                path=request.url.path,
                action=action,
                scan_id=scan_id,
                status_code=status,
            )
        )
        db.commit()
    except Exception:
        db.rollback()


@app.post("/api/v1/scans/snippet", response_model=ScanDetail, tags=["v1"])
def v1_scan_snippet(payload: SnippetIn, db: Db, request: Request):
    user, key = _authenticate_v1(request, db)
    _throttle_v1(user, key)
    detail = scan_snippet(payload, db, user, request)
    _log_v1(db, user, key, request, "scan.create_snippet", detail.id)
    return detail


@app.post("/api/v1/scans/upload", response_model=ScanDetail, tags=["v1"])
async def v1_scan_upload(db: Db, request: Request,
                         file: UploadFile = File(...),
                         project_id: str | None = Form(default=None),
                         language: str | None = Form(default=None)):
    user, key = _authenticate_v1(request, db)
    _throttle_v1(user, key)
    detail = await scan_upload(db, user, request, file, project_id, language)
    _log_v1(db, user, key, request, "scan.create_upload", detail.id)
    return detail


@app.get("/api/v1/scans/{scan_id}", response_model=ScanDetail, tags=["v1"])
def v1_get_scan(scan_id: str, db: Db, request: Request):
    user, _key = _authenticate_v1(request, db)
    detail = get_scan(scan_id, db, user)
    _log_v1(db, user, _key, request, "scan.read", scan_id)
    return detail


@app.get("/api/v1/scans/{scan_id}/findings", response_model=list[FindingOut], tags=["v1"])
def v1_scan_findings(scan_id: str, db: Db, request: Request):
    user, _key = _authenticate_v1(request, db)
    scan = accessible_scan(db, scan_id, user)
    _log_v1(db, user, _key, request, "scan.findings", scan_id)
    return [FindingOut.from_orm_finding(f) for f in scan.findings]


@app.get("/api/v1/scans/{scan_id}/report", tags=["v1"])
def v1_scan_report(scan_id: str, db: Db, request: Request, fmt: str = Query("json")):
    user, _key = _authenticate_v1(request, db)
    response = export_scan(scan_id, db, user, fmt)
    _log_v1(db, user, _key, request, "scan.report", scan_id)
    return response


@app.post("/api/v1/keys", response_model=ApiKeyCreatedOut, status_code=201, tags=["v1"])
def v1_create_key(payload: ApiKeyCreateIn, db: Db, user: CurrentUser, request: Request):
    raw = "ar_live_" + secrets.token_urlsafe(32)
    key = ApiKey(
        user_id=user.id,
        name=payload.name.strip() or "API key",
        key_prefix=raw[:12],
        key_hash=_hash_api_key(raw),
    )
    db.add(key)
    db.flush()
    log_action(db, user, "api_key.created", f"Created API key {key.key_prefix}…", request)
    db.commit()
    db.refresh(key)
    return ApiKeyCreatedOut(
        id=key.id, name=key.name, key_prefix=key.key_prefix,
        usage_count=key.usage_count or 0, last_used_at=key.last_used_at,
        revoked=bool(key.revoked), created_at=key.created_at, api_key=raw,
    )


@app.get("/api/v1/keys", response_model=list[ApiKeyOut], tags=["v1"])
def v1_list_keys(db: Db, user: CurrentUser):
    rows = (
        db.query(ApiKey)
        .filter(ApiKey.user_id == user.id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )
    return [ApiKeyOut.model_validate(k) for k in rows]


@app.delete("/api/v1/keys/{key_id}", status_code=204, tags=["v1"])
def v1_revoke_key(key_id: str, db: Db, user: CurrentUser, request: Request):
    key = db.get(ApiKey, key_id)
    if key is None or key.user_id != user.id:
        raise HTTPException(404, "API key not found")
    if not key.revoked:
        key.revoked = True
        log_action(db, user, "api_key.revoked", f"Revoked API key {key.key_prefix}…", request)
        db.commit()


@app.get("/api/v1/usage", tags=["v1"])
def v1_usage(db: Db, request: Request):
    user, _key = _authenticate_v1(request, db)
    keys = db.query(ApiKey).filter(ApiKey.user_id == user.id).all()
    return {
        "total_requests": sum(k.usage_count or 0 for k in keys),
        "hourly_limit_per_key": _API_KEY_HOURLY_LIMIT,
        "logged_requests": db.query(ApiRequestLog).filter(ApiRequestLog.user_id == user.id).count(),
        "recent": [
            {
                "action": r.action, "method": r.method, "path": r.path,
                "scan_id": r.scan_id, "key_prefix": r.key_prefix,
                "status_code": r.status_code,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in db.query(ApiRequestLog)
            .filter(ApiRequestLog.user_id == user.id)
            .order_by(ApiRequestLog.created_at.desc())
            .limit(20)
            .all()
        ],
        "keys": [ApiKeyOut.model_validate(k).model_dump(mode="json") for k in keys],
    }


# --------------------------------------------------------------------------- #
# public sample demo — real engine output over bundled samples, clearly
# labelled as sample data (never presented as a user's own scan)
# --------------------------------------------------------------------------- #
_DEMO_SAMPLES = {
    "web": ("Vulnerable Web App", "vulnerable-app"),
    "javascript": ("Vulnerable JavaScript App", "demo-javascript"),
}
SAMPLES_DIR = BASE_DIR.parent / "samples"


def _demo_sample(sample: str) -> tuple[str, Path]:
    if sample not in _DEMO_SAMPLES:
        raise HTTPException(
            400, f"Unknown sample '{sample}'. Available: {', '.join(sorted(_DEMO_SAMPLES))}"
        )
    label, dirname = _DEMO_SAMPLES[sample]
    return label, SAMPLES_DIR / dirname


@lru_cache(maxsize=4)
def _demo_result(sample: str):
    _label, path = _demo_sample(sample)
    return scan_path(path)


@app.get("/api/demo", include_in_schema=False)
def demo_scan(sample: str = Query("web")):
    label, _path = _demo_sample(sample)
    result = _demo_result(sample)
    detail = result_to_transient_detail(result, label)
    detail.id = f"demo-{sample}"
    payload = detail.model_dump(mode="json")
    payload["is_sample"] = True
    payload["sample"] = sample
    payload["sample_label"] = label
    return payload


@app.get("/api/demo/report", include_in_schema=False)
def demo_report(sample: str = Query("web"), fmt: str = Query("pdf")):
    label, _path = _demo_sample(sample)
    if fmt.lower() not in ("html", "json", "markdown", "md", "sarif", "pdf"):
        raise HTTPException(400, "Unsupported format — use html, json, markdown, sarif or pdf")
    result = _demo_result(sample)
    content, media_type = export_report(
        result, fmt, title=f"Sample Security Review — {label} (demo data)"
    )
    ext = {"markdown": "md"}.get(fmt.lower(), fmt.lower())
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="aegis-sample-{sample}.{ext}"'},
    )


# --------------------------------------------------------------------------- #
# system notifications (PDF M14)
# --------------------------------------------------------------------------- #
@app.get("/api/notifications", tags=["notifications"])
def list_notifications(db: Db, user: CurrentUser, unread_only: bool = False):
    q = db.query(SystemNotification).filter(SystemNotification.user_id == user.id)
    if unread_only:
        q = q.filter(SystemNotification.is_read.is_(False))
    rows = q.order_by(SystemNotification.created_at.desc()).limit(50).all()
    unread = (
        db.query(func.count(SystemNotification.id))
        .filter(SystemNotification.user_id == user.id, SystemNotification.is_read.is_(False))
        .scalar()
        or 0
    )
    return {
        "items": [NotificationOut.model_validate(r) for r in rows],
        "unread": unread,
    }


@app.post("/api/notifications/{notification_id}/read", tags=["notifications"])
def mark_notification_read(notification_id: str, db: Db, user: CurrentUser):
    n = db.get(SystemNotification, notification_id)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    db.commit()
    return {"ok": True, "unread": _unread_count(db, user.id)}


@app.post("/api/notifications/read-all", tags=["notifications"])
def mark_all_notifications_read(db: Db, user: CurrentUser):
    db.query(SystemNotification).filter(
        SystemNotification.user_id == user.id, SystemNotification.is_read.is_(False)
    ).update({"is_read": True}, synchronize_session=False)
    db.commit()
    return {"ok": True, "unread": 0}


def _unread_count(db: Session, user_id: str) -> int:
    return (
        db.query(func.count(SystemNotification.id))
        .filter(SystemNotification.user_id == user_id, SystemNotification.is_read.is_(False))
        .scalar()
        or 0
    )


# --------------------------------------------------------------------------- #
# supported languages (PDF M15 — selectable at upload, admin-managed)
# --------------------------------------------------------------------------- #
@app.get("/api/languages", response_model=list[LanguageOut], tags=["languages"])
def list_languages(db: Db, user: CurrentUser, enabled_only: bool = True):
    q = db.query(SupportedLanguage)
    if enabled_only:
        q = q.filter(SupportedLanguage.enabled.is_(True))
    rows = q.order_by(SupportedLanguage.name).all()
    engine = {l.lower() for l in ENGINE_LANGUAGES}
    return [
        LanguageOut(
            id=r.id, name=r.name, file_extensions=r.file_extensions,
            enabled=r.enabled, engine_supported=r.name.lower() in engine,
            created_at=r.created_at,
        )
        for r in rows
    ]


@app.post("/api/admin/languages", response_model=LanguageOut, status_code=201, tags=["admin"])
def create_language(payload: LanguageIn, db: Db, request: Request,
                      _: User = admin_permission("platform.settings.manage")):
    name = payload.name.strip()
    engine = {l.lower() for l in ENGINE_LANGUAGES}
    if name.lower() not in engine:
        # no fake capability: only languages the engine can actually analyse
        raise HTTPException(
            400,
            f"'{name}' is not supported by the analysis engine. "
            f"Engine languages: {', '.join(sorted(ENGINE_LANGUAGES))}.",
        )
    if db_get_language(db, name):
        raise HTTPException(409, "That language already exists")
    row = SupportedLanguage(name=name, file_extensions=payload.file_extensions,
                            enabled=payload.enabled)
    db.add(row)
    db.commit()
    db.refresh(row)
    return LanguageOut(id=row.id, name=row.name, file_extensions=row.file_extensions,
                       enabled=row.enabled, engine_supported=True,
                       created_at=row.created_at)


@app.patch("/api/admin/languages/{language_id}", response_model=LanguageOut, tags=["admin"])
def update_language(language_id: str, payload: LanguageUpdate, db: Db, request: Request,
                    _: User = admin_permission("platform.settings.manage")):
    row = db.get(SupportedLanguage, language_id)
    if not row:
        raise HTTPException(404, "Language not found")
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.file_extensions is not None:
        row.file_extensions = payload.file_extensions
    db.commit()
    db.refresh(row)
    engine = {l.lower() for l in ENGINE_LANGUAGES}
    return LanguageOut(id=row.id, name=row.name, file_extensions=row.file_extensions,
                       enabled=row.enabled, engine_supported=row.name.lower() in engine,
                       created_at=row.created_at)


@app.delete("/api/admin/languages/{language_id}", status_code=204, tags=["admin"])
def delete_language(language_id: str, db: Db, request: Request,
                    _: User = admin_permission("platform.settings.manage")):
    row = db.get(SupportedLanguage, language_id)
    if not row:
        raise HTTPException(404, "Language not found")
    db.delete(row)
    db.commit()


# --------------------------------------------------------------------------- #
# AI-assisted review — BRING YOUR OWN KEY (BYOK)
#
# AegisReview never sells AI API access and never spends a platform-owned key
# on a user's behalf. Every provider call below is made with the requesting
# user's OWN key, decrypted for the duration of the request and never returned
# to any client. See aegis/byok.py for the key-handling invariants.
# --------------------------------------------------------------------------- #
_AI_HOURLY_LIMIT = settings.AI_USER_HOURLY_LIMIT
_AI_TEST_HOURLY_LIMIT = settings.AI_TEST_HOURLY_LIMIT
_ai_calls: dict[str, list[float]] = {}
_ai_test_calls: dict[str, list[float]] = {}


def _throttle(bucket: str, user_id: str, limit: int, label: str) -> None:
    """Per-user hourly throttle for provider calls made with a user's key."""
    if not rl.hit(f"ai_{bucket}", user_id, limit, 3600):
        raise HTTPException(429, f"{label} limit reached ({limit}/hour). Please try again later.")


@app.get("/api/ai/status", tags=["ai"])
def ai_review_status(db: Db, user: CurrentUser):
    """AI capability status **for the signed-in user** — never exposes key material.

    ``platform_enabled`` says the feature exists on this deployment.
    ``enabled`` says whether *this user* can actually run an AI review right
    now, i.e. they have their own usable provider configuration. AegisReview
    never falls back to a platform-owned key, so a user without their own key
    gets ``enabled: false`` together with the reason.
    """
    base = ai_module.ai_status()
    cfg = byok_service.public_config(byok_service.get_config(db, user.id))
    ready = bool(cfg and cfg.get("configured") and cfg.get("is_enabled"))
    reason = None
    if not cfg or not cfg.get("configured"):
        reason = "no_api_key"
    elif not cfg.get("is_enabled"):
        reason = "configuration_disabled"
    elif cfg.get("status") not in (None, "connected"):
        reason = cfg.get("status")

    base.update({
        "platform_enabled": True,
        "enabled": ready,
        "reason": reason,
        "configured": bool(cfg and cfg.get("configured")),
        "provider": cfg.get("provider") if cfg else None,
        "provider_label": cfg.get("provider_label") if cfg else None,
        "model": cfg.get("model") if cfg else None,
        "connection_status": cfg.get("status") if cfg else None,
        "connection_status_label": cfg.get("status_label") if cfg else None,
        "last_success_at": cfg.get("last_success_at") if cfg else None,
        "setup_url": "/settings/ai-provider",
    })
    return base


@app.get("/api/ai/providers", tags=["ai"])
def ai_supported_providers():
    """The providers this backend can genuinely connect to.

    Every entry speaks the OpenAI chat-completions protocol, which is what
    ``aegis/ai.py`` implements. No secrets, no environment values.
    """
    return {
        "providers": provider_registry.public_provider_list(),
        "mode": "bring_your_own_key",
        "protocol": "openai-chat-completions",
        "not_supported": [
            {
                "id": "anthropic",
                "label": "Anthropic Claude (direct API)",
                "reason": (
                    "Anthropic's native API uses a different request and response "
                    "shape than this backend implements. Claude models are still "
                    "available through OpenRouter, which does speak the supported "
                    "protocol."
                ),
            },
            {
                "id": "google",
                "label": "Google Gemini (direct API)",
                "reason": (
                    "The native Gemini API uses a different protocol. Gemini models "
                    "are still available through OpenRouter."
                ),
            },
        ],
        "encryption_available": crypto_module.encryption_available(),
    }


@app.get("/api/ai-provider/config", tags=["ai"])
def get_ai_provider_config(db: Db, user: User = require_permission("ai.config.own")):
    """The caller's OWN AI provider configuration.

    Returns a masked key only. The stored key is never returned to any client,
    and there is no endpoint anywhere that returns another user's configuration.
    """
    cfg = byok_service.get_config(db, user.id)
    return {
        "config": byok_service.public_config(cfg),
        "encryption_available": crypto_module.encryption_available(),
        "encryption_message": (
            "" if crypto_module.encryption_available()
            else crypto_module.unavailable_reason()
        ),
        "providers": provider_registry.public_provider_list(),
    }


@app.put("/api/ai-provider/config", tags=["ai"])
def save_ai_provider_config(payload: AIProviderConfigIn, db: Db, request: Request,
                             user: User = require_permission("ai.config.own")):
    """Create or replace the caller's own provider configuration.

    The key is validated, encrypted with Fernet and stored; the plaintext is
    never written to the database, the log or the response.
    """
    try:
        cfg = byok_service.save_config(
            db, user,
            provider=payload.provider,
            api_key=payload.api_key,
            model=payload.model,
            custom_base_url=payload.custom_base_url,
            is_enabled=payload.is_enabled,
        )
    except provider_registry.ProviderConfigError as exc:
        raise HTTPException(400, str(exc)) from None
    except crypto_module.EncryptionUnavailable as exc:
        # Refuse rather than store a plaintext key.
        raise HTTPException(503, str(exc)) from None

    log_action(
        db, user, "ai.provider_configured",
        f"Configured provider {cfg.provider} (model {cfg.model}); key {cfg.key_mask}",
        request,
    )
    db.commit()
    return {"config": byok_service.public_config(cfg), "saved": True}


@app.delete("/api/ai-provider/config", status_code=204, tags=["ai"])
def delete_ai_provider_config(db: Db, request: Request,
                               user: User = require_permission("ai.config.own")):
    """Remove the caller's stored API key permanently."""
    cfg = byok_service.get_config(db, user.id)
    if cfg is None:
        raise HTTPException(404, "No AI provider configuration to remove")
    provider = cfg.provider
    byok_service.delete_config(db, user)
    log_action(db, user, "ai.provider_removed",
               f"Removed AI provider configuration ({provider}) and deleted the stored key",
               request)
    db.commit()


@app.post("/api/ai-provider/test", tags=["ai"])
def test_ai_provider_connection(payload: AIProviderTestIn, db: Db, request: Request,
                                user: User = require_permission("ai.config.own")):
    """Really authenticate against the provider and report what happened.

    "Connected" is returned only when the provider answered a real authenticated
    request with 2xx. The key never appears in the response or the log.
    """
    _throttle("test", user.id, _AI_TEST_HOURLY_LIMIT, "Connection test")

    cfg = byok_service.get_config(db, user.id)
    provider = (payload.provider or (cfg.provider if cfg else "") or "").strip()
    model = (payload.model if payload.model is not None else (cfg.model if cfg else "")) or ""
    custom_base = (
        payload.custom_base_url if payload.custom_base_url is not None
        else (cfg.custom_base_url if cfg else None)
    )

    if not provider:
        raise HTTPException(400, "Select a provider before testing the connection.")

    # Use the supplied key for a pre-save test, else the stored one.
    api_key = (payload.api_key or "").strip()
    if not api_key:
        if cfg is None or not cfg.encrypted_api_key:
            raise HTTPException(
                400,
                "No API key to test. Enter your API key, or save a configuration first.",
            )
        try:
            api_key = crypto_module.decrypt_secret(cfg.encrypted_api_key)
        except crypto_module.EncryptionUnavailable as exc:
            raise HTTPException(503, str(exc)) from None

    result = provider_registry.test_connection(provider, api_key, model, custom_base)

    # Record a sanitized result (only when testing a saved configuration, or
    # when the provider is one we recognise, so history stays meaningful).
    if provider in provider_registry.PROVIDERS:
        byok_service.record_test(
            db, user, provider=provider, model=model, result=result,
            trigger="manual", update_config=(cfg is not None),
        )
        log_action(
            db, user, "ai.connection_tested",
            f"Provider {provider} / model {model or '-'}: {result.status}",
            request,
        )
        db.commit()

    payload_out = result.public_dict()
    payload_out["provider"] = provider
    payload_out["model"] = model
    return payload_out


@app.get("/api/ai-provider/diagnostics", tags=["ai"])
def own_ai_diagnostics(db: Db, user: User = require_permission("ai.config.own"),
                       limit: int = 20):
    """The caller's own sanitized connection-test history."""
    return {"history": byok_service.sanitized_test_history(db, user.id, limit)}


@app.post("/api/scans/{scan_id}/ai-review", response_model=list[AIRecommendationOut], tags=["ai"])
def run_ai_review(scan_id: str, payload: AIReviewIn, db: Db,
                  user: CurrentUser, request: Request):
    """AI-assisted review using the caller's OWN provider key.

    There is no platform-key fallback: without a personal configuration the
    request fails with a clear 503 and rule-based scanning is unaffected.
    """
    scan = accessible_scan(db, scan_id, user)

    # consent is validated before configuration so the contract is testable
    if not payload.consent:
        raise HTTPException(
            400,
            "Explicit consent is required: scan-derived data would be sent to your AI provider.",
        )

    _throttle("review", user.id, _AI_HOURLY_LIMIT, "AI review")

    try:
        credentials = byok_service.credentials_for_user(db, user)
    except ai_module.AIUnavailable as exc:
        raise HTTPException(503, str(exc)) from None

    findings = [FindingOut.from_orm_finding(f).model_dump() for f in scan.findings]
    scan_meta = {
        "target": scan.target, "score": scan.score, "grade": scan.grade,
        "verdict": scan.verdict, "n_critical": scan.n_critical, "n_high": scan.n_high,
        "n_medium": scan.n_medium, "n_low": scan.n_low, "n_info": scan.n_info,
    }
    try:
        recs = ai_module.review(scan_meta, findings, consent=True, credentials=credentials)
    except ai_module.AIUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except ai_module.AIError as exc:
        category = getattr(exc, "category", provider_registry.CONFIGURATION_ERROR)
        # Keep the user's configuration status truthful and give staff a
        # sanitized record to troubleshoot from. The key is never involved.
        if credentials.provider in provider_registry.PROVIDERS:
            byok_service.record_test(
                db, user, provider=credentials.provider, model=credentials.model,
                result=provider_registry.ConnectionResult(
                    status=category, message="", error_category=category,
                    http_status=getattr(exc, "http_status", None),
                ),
                trigger="review",
            )
            db.commit()
        raise HTTPException(502, str(exc)) from None

    for r in recs:
        db.add(
            AIRecommendation(
                scan_id=scan.id, user_id=user.id, title=r["title"],
                message=r["message"], severity=r["severity"],
                file=r["file"], line=r["line"],
                fix_example=r.get("fix_example") or None,
                source="ai", verified=False,
                provider=credentials.provider, model=credentials.model,
            )
        )
    log_action(db, user, "ai.review",
               f"AI review for {scan.target} via {credentials.provider}/"
               f"{credentials.model}: {len(recs)} suggestions", request)
    db.commit()
    rows = (
        db.query(AIRecommendation)
        .filter(AIRecommendation.scan_id == scan.id)
        .order_by(AIRecommendation.created_at.desc())
        .all()
    )
    return [AIRecommendationOut.model_validate(r) for r in rows]


@app.get("/api/scans/{scan_id}/recommendations", response_model=list[AIRecommendationOut], tags=["ai"])
def list_ai_recommendations(scan_id: str, db: Db, user: CurrentUser):
    scan = accessible_scan(db, scan_id, user)
    rows = (
        db.query(AIRecommendation)
        .filter(AIRecommendation.scan_id == scan.id)
        .order_by(AIRecommendation.created_at.desc())
        .all()
    )
    return [AIRecommendationOut.model_validate(r) for r in rows]


# --------------------------------------------------------------------------- #
# BYOK support workflow — Developer and Support dashboards
#
# Both roles help users with AI configuration problems. The information they
# can reach is SANITIZED BY CONSTRUCTION: provider id, model, connection
# status and an error category. There is no route anywhere in this file that
# returns a user's API key, encrypted or otherwise — not even to the Super
# Admin. `ai.diagnostics.read` grants the sanitized view, nothing more.
# --------------------------------------------------------------------------- #
def _sanitized_user_ai_summary(db: Session, target: User) -> dict:
    """What staff may see about a user's AI configuration. Never key material."""
    cfg = byok_service.get_config(db, target.id)
    history = byok_service.sanitized_test_history(db, target.id, 5)
    if cfg is None:
        return {
            "configured": False,
            "provider": None,
            "provider_label": None,
            "model": None,
            "status": None,
            "status_label": "Not configured",
            "error_category": None,
            "last_tested_at": None,
            "last_success_at": None,
            "recent_tests": history,
        }
    spec = provider_registry.PROVIDERS.get(cfg.provider)
    return {
        "configured": True,
        "provider": cfg.provider,
        "provider_label": spec.label if spec else cfg.provider,
        "model": cfg.model,
        # NOTE: key_mask/key_tail are deliberately omitted here. Staff do not
        # need any part of the key, and "never see the key" is easier to
        # guarantee when no fragment of it is ever sent to them.
        "status": cfg.last_test_status,
        "status_label": provider_registry.STATUS_LABELS.get(
            cfg.last_test_status or "", "Not tested"
        ),
        "error_category": cfg.last_error_category,
        "last_tested_at": cfg.last_tested_at.isoformat() if cfg.last_tested_at else None,
        "last_success_at": cfg.last_success_at.isoformat() if cfg.last_success_at else None,
        "recent_tests": history,
    }


def _ticket_staff_view(db: Session, t: SupportTicket) -> dict:
    out = ticket_out(t).model_dump()
    out["category_label"] = TICKET_CATEGORIES.get(t.category, t.category)
    out["is_ai_issue"] = t.category in AI_TICKET_CATEGORIES
    out["developer_name"] = t.developer.full_name if t.developer else None
    out["message_count"] = (
        db.query(func.count(TicketMessage.id))
        .filter(TicketMessage.ticket_id == t.id).scalar() or 0
    )
    return out


def _assert_staff_may_see_ticket(user: User, t: SupportTicket) -> None:
    """Support/admin see the queue; a Developer sees only tickets assigned to them."""
    if user.role in (UserRole.SUPPORT, UserRole.ADMIN, UserRole.SUPER_ADMIN):
        return
    if user.role == UserRole.DEVELOPER:
        if t.developer_id == user.id or t.assigned_to_id == user.id:
            return
        raise HTTPException(404, "Ticket not found")
    raise HTTPException(403, "Support staff privileges required")


@app.get("/api/support/ai-tickets", tags=["support"])
def support_ai_ticket_queue(
    db: Db,
    _: User = require_permission("tickets.ai_support"),
    category: str | None = None,
    status: str | None = None,
    limit: int = 100,
):
    """Configuration/problem ticket queue for the Support dashboard."""
    q = db.query(SupportTicket)
    if category:
        q = q.filter(SupportTicket.category == category)
    if status:
        q = q.filter(SupportTicket.status == TicketStatus(status))
    rows = q.order_by(SupportTicket.created_at.desc()).limit(max(1, min(limit, 200))).all()
    items = [_ticket_staff_view(db, t) for t in rows]
    counts: dict[str, int] = {}
    for t in rows:
        counts[t.category] = counts.get(t.category, 0) + 1
    return {
        "tickets": items,
        "counts": counts,
        "categories": TICKET_CATEGORIES,
        "ai_categories": list(AI_TICKET_CATEGORIES),
    }


@app.get("/api/support/ai-tickets/{ticket_id}", tags=["support"])
def support_ai_ticket_detail(
    ticket_id: str, db: Db, user: User = require_permission("tickets.ai_support")
):
    """One ticket plus the requester's SANITIZED AI configuration summary."""
    t = db.get(SupportTicket, ticket_id)
    if t is None:
        raise HTTPException(404, "Ticket not found")
    _assert_staff_may_see_ticket(user, t)

    messages = (
        db.query(TicketMessage)
        .filter(TicketMessage.ticket_id == t.id)
        .order_by(TicketMessage.created_at.asc())
        .all()
    )
    staff = user.role in (UserRole.SUPPORT, UserRole.DEVELOPER, UserRole.ADMIN, UserRole.SUPER_ADMIN)
    requester = db.get(User, t.creator_id)
    return {
        "ticket": _ticket_staff_view(db, t),
        "messages": [
            TicketMessageOut(
                id=m.id, ticket_id=m.ticket_id, author_id=m.author_id,
                author_role=m.author_role,
                author_name=(m.author.full_name if m.author else None),
                body=m.body, is_internal=m.is_internal, created_at=m.created_at,
            ).model_dump()
            for m in messages if staff or not m.is_internal
        ],
        "requester_ai_config": (
            _sanitized_user_ai_summary(db, requester) if requester else None
        ),
        # Derived purely from the sanitized status/error category — contains no
        # key material — so Support can guide the user without escalating.
        "troubleshooting": _troubleshooting_advice(
            requester and byok_service.get_config(db, requester.id)
        ),
        "diagnostics_notice": (
            "Sanitized diagnostic information only. A user's API key is never "
            "visible to Support, Developers or administrators."
        ),
    }


@app.post("/api/support/ai-tickets/{ticket_id}/message", tags=["support"])
def support_reply_ticket(
    ticket_id: str, payload: TicketMessageIn, db: Db, request: Request,
    user: User = require_permission("tickets.ai_support"),
):
    """Reply on a ticket thread. Internal notes are hidden from the requester."""
    t = db.get(SupportTicket, ticket_id)
    if t is None:
        raise HTTPException(404, "Ticket not found")
    _assert_staff_may_see_ticket(user, t)
    if t.status == TicketStatus.CLOSED:
        raise HTTPException(409, "This ticket is closed")

    body = byok_service.sanitize(payload.body, 5000)
    msg = TicketMessage(
        ticket_id=t.id, author_id=user.id, author_role=user.role.value,
        body=body, is_internal=bool(payload.is_internal),
    )
    db.add(msg)
    if not payload.is_internal:
        t.response = body
        if t.status == TicketStatus.OPEN:
            t.status = TicketStatus.RESPONDED
        notify(db, t.creator_id, "Support replied to your ticket",
               f"'{t.subject}' — open the ticket to read the reply")
    log_action(db, user, "ticket.message",
               f"{'Internal note' if payload.is_internal else 'Reply'} on '{t.subject}'",
               request)
    db.commit()
    db.refresh(t)
    return _ticket_staff_view(db, t)


@app.post("/api/support/ai-tickets/{ticket_id}/assign-developer", tags=["support"])
def assign_ticket_developer(
    ticket_id: str, payload: dict, db: Db, request: Request,
    user: User = require_permission("tickets.assign"),
):
    """Escalate a ticket to a Developer for technical investigation."""
    t = db.get(SupportTicket, ticket_id)
    if t is None:
        raise HTTPException(404, "Ticket not found")
    dev_id = (payload or {}).get("developer_id")
    dev = db.get(User, dev_id) if dev_id else None
    if dev is None or dev.role != UserRole.DEVELOPER or not dev.is_active:
        raise HTTPException(400, "Assign to an active developer account")
    if _is_developer_suspended(db, dev.id):
        raise HTTPException(400, "Selected developer is suspended")
    t.developer_id = dev.id
    t.assigned_to_id = t.assigned_to_id or user.id
    if t.status != TicketStatus.FORWARDED:
        t.status = TicketStatus.FORWARDED
    notify(db, dev.id, "Ticket assigned to you", f"'{t.subject}' needs technical investigation")
    log_action(db, user, "ticket.developer_assigned",
               f"Assigned developer {dev.email} to '{t.subject}'", request)
    db.commit()
    db.refresh(t)
    return _ticket_staff_view(db, t)


@app.get("/api/support/developers", tags=["support"])
def list_developers_for_assignment(db: Db, _: User = require_permission("tickets.assign")):
    """Active developers a ticket can be escalated to (id + name only)."""
    rows = (
        db.query(User)
        .filter(User.role == UserRole.DEVELOPER, User.is_active.is_(True))
        .order_by(User.full_name.asc())
        .all()
    )
    return [{"id": u.id, "full_name": u.full_name, "email": u.email}
            for u in rows if not _is_developer_suspended(db, u.id)]


@app.post("/api/support/ai-tickets/{ticket_id}/resolve", tags=["support"])
def resolve_ticket(
    ticket_id: str, payload: dict, db: Db, request: Request,
    user: User = require_permission("tickets.ai_support"),
):
    """Record resolution notes and close a configuration issue."""
    t = db.get(SupportTicket, ticket_id)
    if t is None:
        raise HTTPException(404, "Ticket not found")
    _assert_staff_may_see_ticket(user, t)
    notes = byok_service.sanitize((payload or {}).get("resolution_notes") or "", 5000)
    if not notes.strip():
        raise HTTPException(400, "Resolution notes are required to resolve a ticket.")
    t.resolution_notes = notes
    t.status = TicketStatus.CLOSED
    t.resolved_at = datetime.now(timezone.utc)
    notify(db, t.creator_id, "Your ticket was resolved", f"'{t.subject}' — {notes[:200]}")
    log_action(db, user, "ticket.resolved", f"Resolved '{t.subject}'", request)
    db.commit()
    db.refresh(t)
    return _ticket_staff_view(db, t)


# --------------------------------------------------------------------------- #
# Developer assistance dashboard (BYOK configuration support)
# --------------------------------------------------------------------------- #
@app.get("/api/developer/ai-support", tags=["developer"])
def developer_ai_support_queue(db: Db, user: User = require_permission("tickets.ai_support")):
    """Assigned configuration-support requests for the Developer dashboard."""
    q = db.query(SupportTicket).filter(
        (SupportTicket.developer_id == user.id)
        | (SupportTicket.assigned_to_id == user.id)
    )
    rows = q.order_by(SupportTicket.created_at.desc()).limit(200).all()
    tickets = [_ticket_staff_view(db, t) for t in rows]
    open_rows = [t for t in rows if t.status != TicketStatus.CLOSED]
    return {
        "tickets": tickets,
        "counts": {
            "total": len(rows),
            "open": len(open_rows),
            "ai_configuration": len([t for t in rows if t.category in AI_TICKET_CATEGORIES]),
            "closed": len(rows) - len(open_rows),
        },
        "categories": TICKET_CATEGORIES,
        "diagnostics_notice": (
            "You can see sanitized diagnostic information — provider, model, status "
            "and error category. Users' API keys are never visible to Developers."
        ),
    }


@app.get("/api/developer/ai-support/{ticket_id}", tags=["developer"])
def developer_ai_support_detail(
    ticket_id: str, db: Db, user: User = require_permission("tickets.ai_support")
):
    """One assigned request with sanitized configuration diagnostics."""
    t = db.get(SupportTicket, ticket_id)
    if t is None:
        raise HTTPException(404, "Ticket not found")
    _assert_staff_may_see_ticket(user, t)
    requester = db.get(User, t.creator_id)
    messages = (
        db.query(TicketMessage)
        .filter(TicketMessage.ticket_id == t.id)
        .order_by(TicketMessage.created_at.asc())
        .all()
    )
    return {
        "ticket": _ticket_staff_view(db, t),
        "requester": (
            {"id": requester.id, "full_name": requester.full_name,
             "email": requester.email} if requester else None
        ),
        "requester_ai_config": (
            _sanitized_user_ai_summary(db, requester) if requester else None
        ),
        "messages": [
            TicketMessageOut(
                id=m.id, ticket_id=m.ticket_id, author_id=m.author_id,
                author_role=m.author_role,
                author_name=(m.author.full_name if m.author else None),
                body=m.body, is_internal=m.is_internal, created_at=m.created_at,
            ).model_dump()
            for m in messages
        ],
        "troubleshooting": _troubleshooting_advice(
            requester and byok_service.get_config(db, requester.id)
        ),
        "diagnostics_notice": (
            "Sanitized diagnostics only. The user's API key cannot be retrieved "
            "from this or any other endpoint."
        ),
    }


def _troubleshooting_advice(cfg) -> list[str]:
    """Static, non-secret guidance keyed off the sanitized error category."""
    if cfg is None:
        return [
            "The user has not configured an AI provider yet. Ask them to open "
            "Settings → AI Provider, choose a provider and paste their own API key.",
            "Rule-based scanning works without any AI key, so they are not blocked.",
        ]
    cat = cfg.last_error_category
    advice = {
        "invalid_api_key": [
            "The provider rejected the key (HTTP 401). Ask the user to generate a "
            "fresh key in their provider console and replace it in Settings → AI Provider.",
            "Check for trailing whitespace or a partially copied key.",
        ],
        "insufficient_permissions": [
            "The key authenticated but lacks access (HTTP 403), or the provider "
            "account has no credit (HTTP 402). Ask the user to check their provider "
            "billing and model access.",
        ],
        "model_not_available": [
            "The key is valid but the selected model is not enabled on the user's "
            "provider account. Ask them to pick a model their key can use.",
        ],
        "provider_unavailable": [
            "The provider could not be reached. This is usually a provider outage or "
            "a network restriction on the user's endpoint. Ask them to retry later.",
        ],
        "configuration_error": [
            "The configuration itself is invalid. For a custom endpoint, confirm the "
            "base URL is public HTTPS and ends in the version path (usually /v1).",
        ],
    }.get(cat or "", [])
    if not advice and cfg.last_test_status == provider_registry.CONNECTED:
        advice = [
            "The last connection test succeeded. If reviews still fail, ask the user "
            "for the exact error message shown in their dashboard.",
        ]
    return advice or [
        "No connection test has been recorded yet. Ask the user to press "
        "'Test connection' in Settings → AI Provider and report the status shown.",
    ]


@app.get("/api/developer/ai-diagnostics", tags=["developer"])
def developer_recent_ai_diagnostics(
    db: Db, _: User = require_permission("ai.diagnostics.read"), limit: int = 50
):
    """Recent SANITIZED connection failures across the platform, for triage.

    Provider, model and error category only — no user is identified by key
    material and no key is present in the response.
    """
    rows = (
        db.query(AIConnectionTest, User.email)
        .join(User, AIConnectionTest.user_id == User.id)
        .order_by(AIConnectionTest.created_at.desc())
        .limit(max(1, min(limit, 200)))
        .all()
    )
    return {
        "diagnostics": [
            {
                "id": t.id,
                "user_email": email,
                "provider": t.provider,
                "provider_label": (
                    provider_registry.PROVIDERS[t.provider].label
                    if t.provider in provider_registry.PROVIDERS else t.provider
                ),
                "model": t.model,
                "status": t.status,
                "status_label": provider_registry.STATUS_LABELS.get(t.status, t.status),
                "error_category": t.error_category,
                "http_status": t.http_status,
                "latency_ms": t.latency_ms,
                "model_available": t.model_available,
                "trigger": t.trigger,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t, email in rows
        ],
        "notice": "Sanitized diagnostics only — no API keys are ever included.",
    }


# ----------------------------------------------------------------------------- #
# Human developer review (Layer C) — the core differentiator
#
# A user may ask a real Developer to verify the findings of their OWN scan.
# Verification is performed exclusively by the ASSIGNED Developer on a request;
# admins route work but never fabricate verdicts. Every verdict records who
# made it and when, and "human verified" is never applied automatically.
# --------------------------------------------------------------------------- #


def _review_or_404(db: Session, review_id: str) -> ReviewRequest:
    r = db.get(ReviewRequest, review_id)
    if not r:
        raise HTTPException(404, "Review request not found")
    return r


def _review_visible_or_404(db: Session, review_id: str, user) -> ReviewRequest:
    r = _review_or_404(db, review_id)
    if not review_service.may_view(r, user):
        raise HTTPException(404, "Review request not found")
    return r


def _active_developers(db: Session) -> list:
    rows = (
        db.query(User)
        .filter(User.role == UserRole.DEVELOPER, User.is_active.is_(True))
        .order_by(User.full_name.asc())
        .all()
    )
    return [u for u in rows if not _is_developer_suspended(db, u.id)]


@app.post("/api/scans/{scan_id}/review-request", response_model=ReviewRequestOut,
          status_code=201, tags=["reviews"])
def create_review_request(
    scan_id: str, payload: ReviewRequestIn, request: Request, db: Db,
    user: User = require_permission("reviews.request.own"),
):
    """Ask a real Developer to verify the findings of YOUR scan.

    The scan must belong to the caller. The review starts in the "requested"
    state; findings are marked Pending Human Review until a Developer actually
    judges each one.
    """
    scan = owned_scan(db, scan_id, user)  # ownership is the real scoping check
    open_existing = (
        db.query(ReviewRequest)
        .filter(
            ReviewRequest.scan_id == scan.id,
            ReviewRequest.requester_id == user.id,
            ReviewRequest.status.in_(review_service.OPEN_STATES),
        )
        .first()
    )
    if open_existing:
        raise HTTPException(409, "An open human review already exists for this scan")
    review = review_service.create_request(
        db, scan=scan, requester=user, question=payload.question
    )
    log_action(db, actor=user, action="review.request.create",
               details=f"human review requested for scan {scan.id}", request=request)
    db.commit()
    db.refresh(review)
    return review_service.review_out(db, review)


@app.get("/api/reviews", response_model=list[ReviewRequestOut], tags=["reviews"])
def list_reviews(db: Db, user: CurrentUser):
    """Reviews visible to the caller.

    Users see their own requests; Developers see requests assigned to them;
    Support/Admin see the whole queue for routing. Each caller gets exactly
    what their role permits — nothing more.
    """
    rows = review_service.list_for_user(db, user)
    return [review_service.review_out(db, r) for r in rows]


@app.get("/api/reviews/{review_id}", tags=["reviews"])
def review_detail(review_id: str, db: Db, user: CurrentUser):
    """Full review thread: findings, the assigned Developer's verdicts, messages.

    Source-code evidence is included ONLY for the assigned Developer (and for
    the requester's own scan). Internal staff notes are never returned to the
    requester.
    """
    r = _review_visible_or_404(db, review_id, user)
    can_see_code = (
        review_service.may_perform(r, user)
        or r.requester_id == user.id
        or user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)
    )
    staff_view = user.role != UserRole.USER or r.requester_id == user.id
    verifications = review_service.verifications_for(db, r.id)
    scan = db.get(Scan, r.scan_id)
    findings_out = []
    if scan:
        for f in scan.findings:
            findings_out.append(review_service.finding_for_review(
                f, verifications.get(f.id), include_code=can_see_code
            ))
    is_requester = r.requester_id == user.id
    return {
        **review_service.review_out(db, r),
        "findings": findings_out,
        "messages": review_service.messages_for(
            r, include_internal=(staff_view or can_see_code) and not is_requester
        ),
        "viewer": {
            "can_verify": review_service.may_perform(r, user),
            "can_message": r.status in review_service.OPEN_STATES,
            "can_see_source": can_see_code,
            "is_requester": is_requester,
        },
    }


@app.post("/api/reviews/{review_id}/assign", response_model=ReviewRequestOut, tags=["reviews"])
def assign_review(
    review_id: str, payload: ReviewAssignIn, db: Db,
    _: User = admin_permission("reviews.manage"),
):
    """Route a review request to an active Developer (Support / Admin).

    Assignment authorizes that Developer — and only that Developer — to work
    this review and see its source evidence.
    """
    r = _review_or_404(db, review_id)
    if r.status in ("completed", "cancelled"):
        raise HTTPException(409, "This review is closed")
    developer = db.get(User, payload.developer_id)
    if not developer or developer.role != UserRole.DEVELOPER or not developer.is_active:
        raise HTTPException(400, "Selected account is not an active Developer")
    if _is_developer_suspended(db, developer.id):
        raise HTTPException(400, "Selected developer is suspended")
    review_service.assign(db, r, developer)
    db.commit()
    db.refresh(r)
    return review_service.review_out(db, r)


@app.get("/api/reviews/{review_id}/developers", tags=["reviews"])
def review_developer_options(review_id: str, db: Db,
                             _: User = admin_permission("reviews.manage")):
    """Active Developers available for assignment (routing UI)."""
    return [
        {"id": d.id, "name": d.full_name, "email": d.email}
        for d in _active_developers(db)
    ]


@app.post("/api/reviews/{review_id}/start", response_model=ReviewRequestOut, tags=["reviews"])
def start_review(review_id: str, db: Db, user: CurrentUser):
    """The assigned Developer marks the review as Under Review."""
    r = _review_visible_or_404(db, review_id, user)
    if not review_service.may_perform(r, user):
        raise HTTPException(403, "Only the assigned Developer can work this review")
    if user.role == UserRole.DEVELOPER and not has_permission(user, "reviews.perform", db):
        raise HTTPException(403, "Your reviews.perform permission is not active.")
    if r.status not in ("assigned", "under_review"):
        raise HTTPException(409, f"Cannot start a review in the '{r.status}' state")
    r.status = "under_review"
    db.commit()
    db.refresh(r)
    return review_service.review_out(db, r)


@app.post("/api/reviews/{review_id}/findings/{finding_id}/verdict", tags=["reviews"])
def record_finding_verdict(
    review_id: str, finding_id: str, payload: FindingVerdictIn, db: Db, user: CurrentUser
):
    """Record the assigned Developer's verdict on one finding.

    This is the only endpoint that can put a finding into a human-verified or
    developer-confirmed false-positive state, and only the assigned Developer
    may call it. Verdicts are attributed and timestamped.
    """
    r = _review_visible_or_404(db, review_id, user)
    if not review_service.may_perform(r, user):
        raise HTTPException(403, "Only the assigned Developer can record verdicts")
    if user.role == UserRole.DEVELOPER and not has_permission(user, "reviews.perform", db):
        raise HTTPException(403, "Your reviews.perform permission is not active.")
    if r.status in ("completed", "cancelled"):
        raise HTTPException(409, "This review is closed")
    finding = db.get(Finding, finding_id)
    if not finding or finding.scan_id != r.scan_id:
        raise HTTPException(404, "Finding not found on this review")
    review_service.record_verdict(
        db, review=r, finding=finding, reviewer=user,
        verdict=payload.verdict, notes=payload.notes,
        recommendation=payload.recommendation,
        severity_override=payload.severity_override,
    )
    db.commit()
    return {
        "finding_id": finding_id,
        "verdict": payload.verdict,
        "verification_state": finding.verification_state,
        "verification_label": review_service.verification_label(finding.verification_state),
        "progress": review_service.verification_summary(db, r),
    }


@app.post("/api/reviews/{review_id}/message", response_model=ReviewMessageOut, tags=["reviews"])
def post_review_message(review_id: str, payload: ReviewMessageIn, db: Db, user: CurrentUser):
    """Add a message to the review conversation.

    The requester and the assigned Developer converse here. Staff may mark a
    note internal, which hides it from the requester — mirrored from support.
    """
    r = _review_visible_or_404(db, review_id, user)
    if r.status in ("completed", "cancelled"):
        raise HTTPException(409, "This review is closed")
    is_staff = user.role != UserRole.USER
    if not (r.requester_id == user.id or review_service.may_perform(r, user) or is_staff):
        raise HTTPException(403, "You are not a participant in this review")
    if payload.is_internal and not (review_service.may_perform(r, user) or is_staff):
        raise HTTPException(403, "Only staff can mark a note internal")
    msg = review_service.add_message(
        db, review=r, author=user, body=payload.body,
        is_internal=payload.is_internal and (review_service.may_perform(r, user) or is_staff),
    )
    db.commit()
    return review_service.message_out(msg)


@app.post("/api/reviews/{review_id}/request-info", response_model=ReviewRequestOut, tags=["reviews"])
def request_additional_info(review_id: str, db: Db, user: CurrentUser):
    """The assigned Developer needs more from the requester."""
    r = _review_visible_or_404(db, review_id, user)
    if not review_service.may_perform(r, user):
        raise HTTPException(403, "Only the assigned Developer can update this review")
    if r.status in ("completed", "cancelled"):
        raise HTTPException(409, "This review is closed")
    r.status = "additional_info_required"
    db.commit()
    db.refresh(r)
    return review_service.review_out(db, r)


@app.post("/api/reviews/{review_id}/complete", response_model=ReviewRequestOut, tags=["reviews"])
def complete_review(review_id: str, payload: ReviewCompleteIn, db: Db, user: CurrentUser):
    """Finish the review with an overall Developer summary.

    Findings the Developer never judged return to "automated" so the platform
    never implies a human checked something they did not.
    """
    r = _review_visible_or_404(db, review_id, user)
    if not review_service.may_perform(r, user):
        raise HTTPException(403, "Only the assigned Developer can complete this review")
    if r.status in ("completed", "cancelled"):
        raise HTTPException(409, "This review is closed")
    review_service.complete(db, r, payload.summary)
    db.commit()
    db.refresh(r)
    return review_service.review_out(db, r)


@app.post("/api/reviews/{review_id}/cancel", response_model=ReviewRequestOut, tags=["reviews"])
def cancel_review(review_id: str, db: Db, user: CurrentUser):
    """The requester withdraws their review request."""
    r = _review_visible_or_404(db, review_id, user)
    if r.requester_id != user.id:
        raise HTTPException(403, "Only the requester can cancel a review")
    if r.status in ("completed", "cancelled"):
        raise HTTPException(409, "This review is already closed")
    review_service.cancel(db, r)
    db.commit()
    db.refresh(r)
    return review_service.review_out(db, r)


@app.get("/api/developer/review-queue", tags=["developer"])
def developer_review_queue(db: Db, _: User = require_permission("reviews.perform")):
    """The calling Developer's assigned review queue with live progress."""
    rows = review_service.developer_queue(db, _)
    return {
        "reviews": [review_service.review_out(db, r) for r in rows],
        "counts": review_service.queue_counts(rows),
    }




# ----------------------------------------------------------------------------- #
# Project-scoped chat (user <-> assigned developer) — master prompt §7
#
# Messages persist in project_messages; only the project owner, the Developer
# assigned to the project, and platform administrators may read or write.
# Fetching the thread stamps read_at on the viewer's received messages, which
# is what the unread indicators elsewhere in the app are computed from.
# ----------------------------------------------------------------------------- #
def _chat_participants(db: Session, project: Project) -> tuple:
    """(owner, assigned developer) for a project — either may be None."""
    owner = db.get(User, project.owner_id)
    dev = db.get(User, project.assigned_to_id) if project.assigned_to_id else None
    return owner, dev


def _chat_unread_for(db: Session, project_id: str, viewer: User) -> int:
    q = (
        db.query(func.count(ProjectMessage.id))
        .filter(
            ProjectMessage.project_id == project_id,
            ProjectMessage.read_at.is_(None),
            ProjectMessage.sender_id != viewer.id,
        )
    )
    if viewer.role == UserRole.DEVELOPER:
        pass  # assigned dev sees messages from the owner and staff alike
    return q.scalar() or 0


def _may_chat(db: Session, project: Project, user: User) -> bool:
    if project.owner_id == user.id:
        return True
    if project.assigned_to_id == user.id:
        return True
    return user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)


@app.get("/api/projects/{project_id}", tags=["projects"])
def project_detail(project_id: str, db: Db, user: CurrentUser):
    """One project with its latest scan and chat unread count.

    Visible to the owner, the assigned Developer, and platform admins.
    """
    p = db.get(Project, project_id)
    if not p or not _may_chat(db, p, user):
        raise HTTPException(404, "Project not found")
    owner, dev = _chat_participants(db, p)
    latest = p.latest_scan
    return {
        "id": p.id,
        "name": p.name,
        "slug": p.slug,
        "description": p.description,
        "language": p.language,
        "owner_id": p.owner_id,
        "owner_name": owner.full_name if owner else None,
        "assigned_to_id": p.assigned_to_id,
        "developer_name": dev.full_name if dev else None,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "latest_scan": {
            "id": latest.id, "score": latest.score, "grade": latest.grade,
            "verdict": latest.verdict, "created_at": latest.created_at.isoformat(),
        } if latest else None,
        "unread_messages": _chat_unread_for(db, p.id, user),
    }


@app.get("/api/projects/{project_id}/messages", tags=["chat"])
def project_messages(project_id: str, db: Db, user: CurrentUser):
    """The project's chat thread. Reading the thread marks received messages read."""
    p = db.get(Project, project_id)
    if not p or not _may_chat(db, p, user):
        raise HTTPException(404, "Project not found")
    now = utcnow()
    rows = (
        db.query(ProjectMessage)
        .filter(ProjectMessage.project_id == p.id)
        .order_by(ProjectMessage.created_at.asc())
        .limit(500)
        .all()
    )
    # mark everything the viewer did NOT write as read
    changed = False
    for m in rows:
        if m.sender_id != user.id and m.read_at is None:
            m.read_at = now
            changed = True
    if changed:
        db.commit()
    return {
        "project_id": p.id,
        "project_name": p.name,
        "messages": [
            {
                "id": m.id,
                "sender_id": m.sender_id,
                "sender_name": m.sender.full_name if m.sender else None,
                "sender_role": m.sender_role,
                "body": m.body,
                "read_at": m.read_at.isoformat() if m.read_at else None,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ],
    }


@app.post("/api/projects/{project_id}/messages", status_code=201, tags=["chat"])
def send_project_message(project_id: str, payload: ReviewMessageIn, db: Db, user: CurrentUser):
    """Post to the project chat. Owner, assigned Developer, or admin."""
    p = db.get(Project, project_id)
    if not p or not _may_chat(db, p, user):
        raise HTTPException(404, "Project not found")
    body = (payload.body or "").strip()
    if not body:
        raise HTTPException(422, "Message body must not be empty")
    msg = ProjectMessage(
        id=new_id(),
        project_id=p.id,
        sender_id=user.id,
        sender_role=user.role.value if hasattr(user.role, "value") else str(user.role),
        body=body[:4000],
    )
    db.add(msg)
    db.commit()
    return {
        "id": msg.id,
        "sender_id": msg.sender_id,
        "sender_name": user.full_name,
        "sender_role": msg.sender_role,
        "body": msg.body,
        "read_at": None,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


@app.get("/api/chat/unread", tags=["chat"])
def chat_unread(db: Db, user: CurrentUser):
    """Unread chat counts for every project the caller participates in."""
    if user.role == UserRole.DEVELOPER:
        projects = (
            db.query(Project)
            .filter(Project.assigned_to_id == user.id)
            .all()
        )
    elif user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN):
        projects = db.query(Project).all()
    else:
        projects = db.query(Project).filter(Project.owner_id == user.id).all()
    out = []
    for p in projects:
        n = _chat_unread_for(db, p.id, user)
        out.append({"project_id": p.id, "project_name": p.name, "unread": n})
    out.sort(key=lambda x: -x["unread"])
    return {"projects": out, "total_unread": sum(x["unread"] for x in out)}


@app.post("/api/tickets/{ticket_id}/messages", status_code=201, tags=["tickets"])
def ticket_user_message(ticket_id: str, payload: TicketMessageIn, db: Db, user: CurrentUser):
    """The ticket CREATOR replies to their own ticket (master prompt §10 step 9)."""
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    if t.creator_id != user.id:
        raise HTTPException(404, "Ticket not found")  # existence hidden from others
    if t.status == TicketStatus.CLOSED:
        raise HTTPException(409, "This ticket is closed")
    body = (payload.body or "").strip()
    if not body:
        raise HTTPException(422, "Message body must not be empty")
    msg = TicketMessage(
        ticket_id=t.id,
        author_id=user.id,
        author_role=user.role.value if hasattr(user.role, "value") else str(user.role),
        body=body[:4000],
        is_internal=False,
    )
    db.add(msg)
    if t.status == TicketStatus.RESPONDED:
        t.status = TicketStatus.OPEN  # back in the support queue
    db.commit()
    return {
        "id": msg.id, "author_id": msg.author_id, "author_role": msg.author_role,
        "body": msg.body, "is_internal": False,
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


@app.post("/api/tickets/{ticket_id}/close", response_model=TicketOut, tags=["tickets"])
def ticket_user_close(ticket_id: str, db: Db, user: CurrentUser, request: Request):
    """The ticket CREATOR closes (confirms resolution of) their own ticket."""
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found")
    if t.creator_id != user.id:
        raise HTTPException(404, "Ticket not found")
    if t.status == TicketStatus.CLOSED:
        raise HTTPException(409, "This ticket is already closed")
    t.status = TicketStatus.CLOSED
    log_action(db, actor=user, action="ticket.close",
               details=f"creator closed ticket {t.id}", request=request)
    db.commit()
    db.refresh(t)
    return t


@app.post("/api/reviews/{review_id}/status", response_model=ReviewRequestOut, tags=["reviews"])
def set_review_status(review_id: str, payload: ReviewStatusIn, db: Db, user: CurrentUser):
    """Move a review through the fix-verification loop with server-side
    transition rules (master prompt §6 suggested statuses).

    The ASSIGNED Developer drives fix_suggested / verification_in_progress /
    resolved / reopened; the requester may only mark fix_submitted. Resolving
    records the developer's summary and reverts any findings nobody judged.
    """
    r = _review_visible_or_404(db, review_id, user)
    target = payload.status
    allowed_next = REVIEW_TRANSITIONS.get(r.status, ())
    if target not in allowed_next:
        raise HTTPException(
            409, f"Cannot move a review from '{r.status}' to '{target}'")
    is_dev = review_service.may_perform(r, user)
    is_requester = r.requester_id == user.id
    dev_targets = {"fix_suggested", "verification_in_progress", "resolved",
                   "reopened", "under_review", "additional_info_required"}
    if target == "fix_submitted":
        if not is_requester:
            raise HTTPException(403, "Only the requester can submit a fix")
    elif target in dev_targets or target == "completed":
        if not is_dev:
            raise HTTPException(403, "Only the assigned Developer can set this status")
    else:
        raise HTTPException(403, "You cannot set this status")
    if target == "resolved":
        review_service.complete(db, r, payload.summary or "")
        r.status = "resolved"
        r.completed_at = utcnow()
    elif target == "fix_submitted":
        r.status = "fix_submitted"
        if payload.note:
            review_service.add_message(db, review=r, author=user, body=payload.note,
                                       is_internal=False)
    elif target == "reopened":
        r.status = "reopened"
        if payload.note:
            review_service.add_message(db, review=r, author=user, body=payload.note,
                                       is_internal=False)
    elif target == "fix_suggested":
        r.status = "fix_suggested"
        if payload.note:
            review_service.add_message(db, review=r, author=user, body=payload.note,
                                       is_internal=True)
    else:
        r.status = target
    db.commit()
    db.refresh(r)
    return review_service.review_out(db, r)


# ----------------------------------------------------------------------------- #
# stats, rules, admin
# --------------------------------------------------------------------------- #
@app.get("/api/stats", response_model=StatsOut, tags=["insights"])
def stats(db: Db, user: CurrentUser):
    """Dashboard aggregates, computed in SQL.

    The previous implementation loaded **every** scan of the user and
    lazy-iterated ``scan.findings`` per row — 1 + N_scans + N_findings
    queries per dashboard visit (58 queries at 56 scans in the measured
    harness). Aggregation now happens in five GROUP BY queries regardless
    of how many scans the user has; response shape is unchanged.
    """
    owner = Scan.owner_id == user.id

    # 1 — totals: count, average score, files scanned, severity sums
    sums = db.query(
        func.count(Scan.id),
        func.avg(Scan.score),
        func.sum(Scan.files_scanned),
        func.sum(Scan.n_critical),
        func.sum(Scan.n_high),
        func.sum(Scan.n_medium),
        func.sum(Scan.n_low),
        func.sum(Scan.n_info),
    ).filter(owner).first()
    total_scans = sums[0] or 0
    avg_score = int(round(sums[1])) if (sums[1] is not None and total_scans) else 100
    files_scanned = sums[2] or 0
    sev = {"critical": sums[3] or 0, "high": sums[4] or 0, "medium": sums[5] or 0,
           "low": sums[6] or 0, "info": sums[7] or 0}

    # 2 — score trend: the last 30 scans, columns only (no full entities)
    trend_rows = db.query(
        Scan.id, Scan.created_at, Scan.score, Scan.target, Scan.n_critical, Scan.n_high,
    ).filter(owner).order_by(Scan.created_at.desc()).limit(30).all()
    trend = [
        {"id": t.id, "date": t.created_at.isoformat(), "score": t.score,
         "target": t.target, "critical": t.n_critical, "high": t.n_high}
        for t in reversed(trend_rows)
    ]

    # 3/4/5 — finding-level aggregates over the user's scans
    fbase = db.query(Finding).join(Scan, Finding.scan_id == Scan.id).filter(owner)
    triage_rows = fbase.with_entities(Finding.status, func.count(Finding.id)).group_by(Finding.status).all()
    triage = {status: n for status, n in triage_rows}
    langs_rows = fbase.with_entities(Finding.language, func.count(Finding.id)).group_by(Finding.language).all()
    langs = {lang: n for lang, n in langs_rows}
    top_rows = (
        fbase.with_entities(Finding.rule_id, Finding.title, func.count(Finding.id))
        .group_by(Finding.rule_id, Finding.title)
        .order_by(func.count(Finding.id).desc()).limit(8).all()
    )
    top = [{"rule_id": rule_id, "title": title, "count": n} for rule_id, title, n in top_rows]

    return StatsOut(
        total_scans=total_scans,
        avg_score=avg_score,
        trend=trend,
        by_severity=sev,
        top_rules=top,
        languages=langs,
        rules_available=len(RULES),
        files_scanned=files_scanned,
        remediation={
            "total": sum(triage.values()),
            "open": triage.get("open", 0),
            "fixed": triage.get("fixed", 0),
            "ignored": triage.get("ignored", 0),
            "false_positive": triage.get("false-positive", 0),
            "progress_pct": int(round(100 * triage.get("fixed", 0) / sum(triage.values()))) if triage else 0,
        },
    )


@app.get("/api/rules", response_model=list[RuleOut], tags=["insights"])
def list_rules():
    return [
        RuleOut(
            id=r.id, title=r.title, severity=r.severity, cwe=r.cwe, owasp=r.owasp,
            languages=list(r.languages), why=r.why, fix_hint=r.fix_hint, tags=list(r.tags),
        )
        for r in RULES
    ]


@app.get("/api/admin/diagnostics", tags=["admin"])
def admin_diagnostics(_: User = admin_permission("platform.settings.manage")):
    """Last unhandled server errors — exception class, route template
    (ids collapsed), request id, truncated message. No stack traces, no
    payloads, no credentials. Gives the operator a minimal view of what is
    failing when platform logs are not reachable."""
    return {"errors": diag.snapshot()}


@app.get("/api/admin/settings", tags=["admin"])
def admin_settings(db: Db, _: User = admin_permission("platform.settings.manage")):
    """Platform service status for the Admin Panel. Booleans/names only —
    API keys, SMTP password and the database URL are never exposed."""
    return {
        "engine_version": ENGINE_VERSION,
        "rules": len(RULES),
        "languages_enabled": db.query(func.count(SupportedLanguage.id))
        .filter(SupportedLanguage.enabled.is_(True)).scalar(),
        "ai_configured": settings.ai_configured,
        "ai_model": settings.AI_MODEL if settings.ai_configured else None,
        "smtp_configured": settings.smtp_configured,
        "registration_allowed": settings.ALLOW_REGISTRATION,
        "database_engine": db.bind.dialect.name if db.bind is not None else "unknown",
        "admin_exists": db.query(User).filter(User.role == UserRole.ADMIN).first() is not None,
    }


@app.get("/api/admin/api-keys", tags=["admin"])
def admin_api_keys(db: Db, _: User = admin_permission("api.keys.manage")):
    """Platform-wide API customer view: every key with its owning account."""
    rows = (
        db.query(ApiKey, User)
        .join(User, ApiKey.user_id == User.id)
        .order_by(ApiKey.created_at.desc())
        .limit(500)
        .all()
    )
    return {
        "total": len(rows),
        "keys": [
            {
                "id": k.id, "name": k.name, "key_prefix": k.key_prefix,
                "revoked": bool(k.revoked), "usage_count": k.usage_count or 0,
                "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
                "created_at": k.created_at.isoformat() if k.created_at else None,
                "owner_id": u.id, "owner_email": u.email, "owner_name": u.full_name,
            }
            for k, u in rows
        ],
    }


@app.delete("/api/admin/api-keys/{key_id}", status_code=204, tags=["admin"])
def admin_revoke_api_key(key_id: str, db: Db, request: Request,
                          user: User = admin_permission("api.keys.manage")):
    key = db.get(ApiKey, key_id)
    if key is None:
        raise HTTPException(404, "API key not found")
    if not key.revoked:
        key.revoked = True
        log_action(db, user, "admin.api_key_revoked", f"Revoked API key {key.key_prefix}…", request)
        db.commit()


@app.get("/api/admin/api-usage", tags=["admin"])
def admin_api_usage(db: Db, user: User = admin_permission("api.usage.read")):
    """Aggregate API usage analytics for the Admin Panel."""
    keys = db.query(ApiKey).all()
    owners = {u.id: u.email for u in db.query(User).all()}
    start_of_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    top = sorted(keys, key=lambda k: -(k.usage_count or 0))[:5]
    return {
        "total_keys": len(keys),
        "active_keys": sum(1 for k in keys if not k.revoked),
        "customers": len({k.user_id for k in keys}),
        "total_requests": sum(k.usage_count or 0 for k in keys),
        "logged_requests": db.query(ApiRequestLog).count(),
        "requests_today": db.query(ApiRequestLog).filter(ApiRequestLog.created_at >= start_of_day).count(),
        "top_keys": [
            {
                "key_prefix": k.key_prefix, "name": k.name,
                "usage_count": k.usage_count or 0,
                "owner_email": owners.get(k.user_id, ""),
            }
            for k in top
        ],
    }


@app.get("/api/admin/api-customers", tags=["admin"])
def admin_api_customers(db: Db, _: User = admin_permission("api.customers.manage")):
    """Every API customer with their keys and consumption.

    Gated on ``api.customers.manage`` — a Super-Admin-exclusive permission in
    ROLE_PERMISSIONS — so customer administration is distinct from the
    day-to-day key view.
    """
    users = {u.id: u for u in db.query(User).all()}
    by_owner: dict[str, list[ApiKey]] = {}
    for key in db.query(ApiKey).all():
        by_owner.setdefault(key.user_id, []).append(key)
    requests_by_user: dict[str, int] = {}
    for uid, count in db.query(ApiRequestLog.user_id, func.count(ApiRequestLog.id)).group_by(
        ApiRequestLog.user_id
    ).all():
        if uid:
            requests_by_user[uid] = int(count)

    customers = []
    for uid, keys in by_owner.items():
        owner = users.get(uid)
        customers.append({
            "user_id": uid,
            "email": owner.email if owner else "—",
            "full_name": owner.full_name if owner else "—",
            "is_active": bool(owner.is_active) if owner else False,
            "role": owner.role.value if owner else "—",
            "keys": len(keys),
            "active_keys": sum(1 for k in keys if not k.revoked),
            "total_requests": sum(k.usage_count or 0 for k in keys),
            "logged_requests": requests_by_user.get(uid, 0),
            "last_used_at": max(
                (k.last_used_at for k in keys if k.last_used_at), default=None
            ),
            "created_at": owner.created_at if owner else None,
        })
    customers.sort(key=lambda c: -c["total_requests"])
    return {"total_customers": len(customers), "customers": customers}


@app.get("/api/admin/health", tags=["admin"])
def admin_health(db: Db, user: User = admin_permission("audit_logs.read")):
    """Richer admin-only platform health (counts; no sensitive values)."""
    return {
        "status": "ok",
        "version": settings.VERSION,
        "engine": ENGINE_VERSION,
        "rules": len(RULES),
        "database_engine": db.bind.dialect.name if db.bind is not None else "unknown",
        "counts": {
            "users": db.query(User).count(),
            "projects": db.query(Project).count(),
            "scans": db.query(Scan).count(),
            "findings": db.query(Finding).count(),
            "api_keys": db.query(ApiKey).count(),
            "open_tickets": db.query(SupportTicket).filter(SupportTicket.status == TicketStatus.OPEN).count(),
            "audit_log_entries": db.query(SystemLog).count(),
        },
    }


@app.get("/api/admin/overview", tags=["admin"])
def admin_overview(db: Db, _: User = admin_permission("reports.read")):
    severity_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for sev, n in db.query(Finding.severity, func.count(Finding.id)).group_by(Finding.severity).all():
        key = str(sev.value if hasattr(sev, "value") else sev).lower()
        if key in severity_counts:
            severity_counts[key] = int(n)
    return {
        "findings_critical": severity_counts["critical"],
        "findings_high": severity_counts["high"],
        "findings_medium": severity_counts["medium"],
        "findings_low": severity_counts["low"],
        "users": db.query(func.count(User.id)).scalar(),
        "scans": db.query(func.count(Scan.id)).scalar(),
        "findings": db.query(func.count(Finding.id)).scalar(),
        "projects": db.query(func.count(Project.id)).scalar(),
        "tickets": db.query(func.count(SupportTicket.id)).scalar(),
        "open_tickets": db.query(func.count(SupportTicket.id))
        .filter(SupportTicket.status == TicketStatus.OPEN).scalar(),
        "languages": db.query(func.count(SupportedLanguage.id))
        .filter(SupportedLanguage.enabled.is_(True)).scalar(),
        "reports": db.query(func.count(Report.id)).scalar(),
        "notifications": db.query(func.count(SystemNotification.id)).scalar(),
        "avg_score": round(db.query(func.avg(Scan.score)).scalar() or 100, 1),
        "engine_version": ENGINE_VERSION,
        "rules": len(RULES),
    }


# --------------------------------------------------------------------------- #
# admin management (PDF M2 — users, projects, analysis records, languages, logs)
# --------------------------------------------------------------------------- #


@app.patch("/api/projects/{project_id}", response_model=ProjectOut, tags=["projects"])
def assign_project(project_id: str, payload: ProjectAssignIn, db: Db, request: Request,
                   admin: User = admin_permission("projects.manage")):
    """Admin: assign a developer to a project — drives the Developer dashboard."""
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Project not found")
    if payload.assigned_to_id:
        dev = db.get(User, payload.assigned_to_id)
        if not dev or not dev.is_active or dev.role not in (UserRole.DEVELOPER, UserRole.ADMIN):
            raise HTTPException(400, "Assign to an active developer or admin")
        p.assigned_to_id = dev.id
        log_action(db, admin, "project.assign",
                   f"Assigned {dev.email} to project {p.name}", request)
    else:
        p.assigned_to_id = None
        log_action(db, admin, "project.unassign",
                   f"Unassigned project {p.name}", request)
    db.commit()
    return _project_out(db, p)


@app.get("/api/admin/reports", tags=["admin"])
def admin_reports(db: Db, _: User = admin_permission("reports.read")):
    """All generated reports across users — Admin dashboard report history."""
    rows = db.query(Report).order_by(Report.created_at.desc()).limit(200).all()
    emails: dict[str, str] = {}
    names: dict[str, str] = {}
    if rows:
        users = db.query(User).filter(User.id.in_({r.user_id for r in rows})).all()
        emails = {u.id: u.email for u in users}
        names = {u.id: u.full_name for u in users}
    return [
        {
            **ReportOut.model_validate(r).model_dump(),
            "user_email": emails.get(r.user_id, "—"),
            "user_name": names.get(r.user_id, "—"),
        }
        for r in rows
    ]
@app.get("/api/admin/users", response_model=list[UserOut], tags=["admin"])
def admin_list_users(db: Db, _: User = admin_permission("users.read"), limit: int = 500):
    rows = (
        db.query(User)
        .order_by(User.created_at.desc())
        .limit(max(1, min(limit, 2000)))
        .all()
    )
    return [UserOut.model_validate(u) for u in rows]


@app.patch("/api/admin/users/{user_id}", response_model=UserOut, tags=["admin"])
def admin_update_user(user_id: str, payload: AdminUserUpdate, db: Db, request: Request,
                      admin: User = admin_permission("users.update")):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    changes: dict[str, str] = {}
    if payload.role is not None and payload.role != target.role.value:
        # never let an admin lock themselves out or silently lose admin
        if target.id == admin.id:
            raise HTTPException(400, "You cannot change your own role")
        new_role = UserRole(payload.role)
        # Granting, revoking or otherwise changing an admin-tier role (ADMIN or
        # SUPER_ADMIN) — or editing an account that already holds one — is a
        # Super-Admin-only operation, enforced server-side on every call. An
        # ADMIN may still assign the lower roles (user/developer/support) it has
        # always been able to, via its users.update permission.
        if (new_role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)
                or target.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)):
            if admin.role != UserRole.SUPER_ADMIN:
                raise HTTPException(403, "Only a Super Admin may change admin-tier roles")
        target.role = new_role
        changes["role"] = payload.role
    if payload.is_active is not None and payload.is_active != target.is_active:
        # suspend / restore is its own permission, distinct from users.update
        if not has_permission(admin, "users.suspend"):
            raise HTTPException(403, "Missing permission: users.suspend")
        if target.id == admin.id and payload.is_active is False:
            raise HTTPException(400, "You cannot deactivate your own account")
        # an ADMIN may not suspend or restore an admin-tier account
        if target.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN) and admin.role != UserRole.SUPER_ADMIN:
            raise HTTPException(403, "Only a Super Admin may suspend an admin account")
        target.is_active = payload.is_active
        changes["is_active"] = str(payload.is_active)
    if payload.full_name is not None:
        if target.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN) and admin.role != UserRole.SUPER_ADMIN:
            raise HTTPException(403, "Only a Super Admin may modify an admin account")
        target.full_name = payload.full_name.strip()
        changes["full_name"] = target.full_name
    if payload.password is not None:
        if target.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN) and admin.role != UserRole.SUPER_ADMIN:
            raise HTTPException(403, "Only a Super Admin may reset an admin password")
        target.hashed_password = hash_password(payload.password)
        changes["password"] = "reset"   # never record the value itself
    if not changes:
        return UserOut.model_validate(target)
    log_action(
        db, admin, "admin.user_updated",
        f"Updated {target.email}: " + ", ".join(f"{k}={v}" for k, v in changes.items()),
        request,
    )
    db.commit()
    db.refresh(target)
    return UserOut.model_validate(target)


@app.delete("/api/admin/users/{user_id}", status_code=204, tags=["admin"])
def admin_delete_user(user_id: str, db: Db, request: Request,
                      admin: User = admin_permission("users.delete")):
    """Delete a user account and its owned data. Safeguards: never the
    caller's own account, never an admin-tier account unless the caller is the
    Super Admin, and never the last admin. Audit-logged. Irreversible."""
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if target.id == admin.id:
        raise HTTPException(400, "You cannot delete your own account")
    # A plain ADMIN may never delete an admin-tier account — above all not the
    # Super Admin. Enforced server-side from the caller's database role.
    if target.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN) and admin.role != UserRole.SUPER_ADMIN:
        raise HTTPException(403, "Only a Super Admin may delete an admin account")
    # Never remove the last account that can still administer the platform.
    if target.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN) and db.query(func.count(User.id)).filter(
        User.role.in_((UserRole.ADMIN, UserRole.SUPER_ADMIN))
    ).scalar() <= 1:
        raise HTTPException(400, "Cannot delete the last admin account")
    email = target.email
    project_ids = [row[0] for row in db.query(Project.id).filter(Project.owner_id == target.id).all()]
    scan_q = db.query(Scan.id).filter(Scan.owner_id == target.id)
    if project_ids:
        scan_q = scan_q.union(db.query(Scan.id).filter(Scan.project_id.in_(project_ids)))
    scan_ids = [row[0] for row in scan_q.all()]
    if scan_ids:
        db.query(Finding).filter(Finding.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(ProjectFile).filter(ProjectFile.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(AIRecommendation).filter(AIRecommendation.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(ProjectHealthScore).filter(ProjectHealthScore.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(Report).filter(Report.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(Scan).filter(Scan.id.in_(scan_ids)).delete(synchronize_session=False)
    if project_ids:
        db.query(ProjectFile).filter(ProjectFile.project_id.in_(project_ids)).delete(synchronize_session=False)
        db.query(ProjectHealthScore).filter(ProjectHealthScore.project_id.in_(project_ids)).delete(synchronize_session=False)
        db.query(Project).filter(Project.id.in_(project_ids)).delete(synchronize_session=False)
    db.query(Report).filter(Report.user_id == target.id).delete(synchronize_session=False)
    db.query(AIRecommendation).filter(AIRecommendation.user_id == target.id).delete(synchronize_session=False)
    db.query(SupportTicket).filter(SupportTicket.creator_id == target.id).delete(synchronize_session=False)
    db.query(SupportTicket).filter(SupportTicket.assigned_to_id == target.id).update(
        {"assigned_to_id": None}, synchronize_session=False
    )
    db.query(SystemNotification).filter(SystemNotification.user_id == target.id).delete(synchronize_session=False)
    db.query(OAuthCode).filter(OAuthCode.user_id == target.id).delete(synchronize_session=False)
    db.delete(target)
    log_action(db, admin, "admin.user_deleted", f"Deleted user {email}", request)
    db.commit()


@app.get("/api/admin/projects", tags=["admin"])
def admin_list_projects(db: Db, _: User = admin_permission("projects.read")):
    rows = (
        db.query(Project, User.email, User.full_name)
        .join(User, Project.owner_id == User.id)
        .order_by(Project.created_at.desc())
        .limit(200)
        .all()
    )
    return [
        {
            "id": p.id, "name": p.name, "slug": p.slug, "language": p.language,
            "created_at": p.created_at, "owner_email": email, "owner_name": name,
            "scan_count": db.query(func.count(Scan.id)).filter(Scan.project_id == p.id).scalar() or 0,
        }
        for p, email, name in rows
    ]


@app.delete("/api/admin/projects/{project_id}", status_code=204, tags=["admin"])
def admin_delete_project(project_id: str, db: Db, request: Request,
                         admin: User = admin_permission("projects.delete")):
    """Delete a project with its scans, findings and reports. Audit-logged."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    name = project.name
    scan_ids = [row[0] for row in db.query(Scan.id).filter(Scan.project_id == project_id).all()]
    if scan_ids:
        db.query(Finding).filter(Finding.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(ProjectFile).filter(ProjectFile.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(AIRecommendation).filter(AIRecommendation.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(ProjectHealthScore).filter(ProjectHealthScore.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(Report).filter(Report.scan_id.in_(scan_ids)).delete(synchronize_session=False)
        db.query(Scan).filter(Scan.id.in_(scan_ids)).delete(synchronize_session=False)
    db.query(ProjectHealthScore).filter(ProjectHealthScore.project_id == project_id).delete(synchronize_session=False)
    db.delete(project)
    log_action(db, admin, "admin.project_deleted", f"Deleted project {name}", request)
    db.commit()


@app.get("/api/admin/scans", tags=["admin"])
def admin_list_scans(db: Db, _: User = admin_permission("scans.read"), limit: int = 100):
    """PDF §2.1.1: administrators review stored analysis results."""
    rows = (
        db.query(Scan, User.email)
        .join(User, Scan.owner_id == User.id)
        .order_by(Scan.created_at.desc())
        .limit(min(limit, 500))
        .all()
    )
    return [
        {
            "id": s.id, "target": s.target, "source_kind": s.source_kind,
            "score": s.score, "grade": s.grade, "status": s.status.value,
            "n_critical": s.n_critical, "n_high": s.n_high,
            "n_medium": s.n_medium, "n_low": s.n_low,
            "files_scanned": s.files_scanned, "created_at": s.created_at,
            "owner_email": email,
        }
        for s, email in rows
    ]


@app.delete("/api/admin/scans/{scan_id}", status_code=204, tags=["admin"])
def admin_delete_scan(scan_id: str, db: Db, request: Request,
                      admin: User = admin_permission("scans.manage")):
    """Delete any security review platform-wide — ``scans.manage``. Audit-logged."""
    scan = db.get(Scan, scan_id)
    if not scan:
        raise HTTPException(404, "Scan not found")
    target = scan.target
    owner = db.get(User, scan.owner_id)
    db.query(Finding).filter(Finding.scan_id == scan_id).delete(synchronize_session=False)
    db.query(ProjectFile).filter(ProjectFile.scan_id == scan_id).delete(synchronize_session=False)
    db.query(AIRecommendation).filter(AIRecommendation.scan_id == scan_id).delete(synchronize_session=False)
    db.query(ProjectHealthScore).filter(ProjectHealthScore.scan_id == scan_id).delete(synchronize_session=False)
    db.query(Report).filter(Report.scan_id == scan_id).delete(synchronize_session=False)
    db.delete(scan)
    log_action(
        db, admin, "admin.scan_deleted",
        f"Deleted review of {target} owned by {owner.email if owner else '—'}", request,
    )
    db.commit()


@app.get("/api/admin/logs", tags=["admin"])
def admin_list_logs(db: Db, _: User = admin_permission("audit_logs.read"), limit: int = 100):
    """PDF §4.1.7 system_logs — monitor system activity."""
    rows = (
        db.query(SystemLog)
        .order_by(SystemLog.created_at.desc())
        .limit(min(limit, 500))
        .all()
    )
    actor_emails = {
        u.id: u.email for u in db.query(User).all()
    }
    return [
        {
            "id": log.id, "action": log.action, "role": log.role,
            "details": log.details, "ip_address": log.ip_address,
            "actor_email": actor_emails.get(log.actor_id),
            "created_at": log.created_at,
        }
        for log in rows
    ]


@app.get("/api/admin/tickets", response_model=list[TicketOut], tags=["admin"])
def admin_list_tickets(db: Db, _: User = admin_permission("tickets.manage")):
    rows = db.query(SupportTicket).order_by(SupportTicket.created_at.desc()).limit(200).all()
    return [ticket_out(t) for t in rows]


# --------------------------------------------------------------------------- #
# super-admin RBAC surface (server-side enforced; the browser never asserts role)
# --------------------------------------------------------------------------- #

@app.get("/api/admin/roles", tags=["admin"])
def admin_role_matrix(db: Db, _: SuperAdminUser):
    """Permission matrix for every role — Super Admin only."""
    return {
        "roles": {role: sorted(permissions_for_role(role)) for role in ROLE_PERMISSIONS},
        "all_permissions": sorted(ALL_PERMISSIONS),
    }


@app.get("/api/admin/platform", tags=["admin"])
def admin_platform_settings(db: Db, _: SuperAdminUser):
    """Current persisted platform toggles — Super Admin only."""
    keys = list(DEFAULT_PLATFORM_SETTINGS.keys())
    with SessionLocal() as sdb:
        rows = {r.key: r.value for r in sdb.query(PlatformSetting).all()}
    return {
        "settings": {k: rows.get(k, DEFAULT_PLATFORM_SETTINGS[k]) for k in keys},
        "editable": keys,
    }


@app.patch("/api/admin/platform", tags=["admin"])
def admin_update_platform(
    payload: PlatformSettingsIn, db: Db, admin: SuperAdminUser, request: Request
):
    """Update platform toggles — Super Admin only, audit-logged."""
    changes: list[str] = []
    for key in DEFAULT_PLATFORM_SETTINGS:
        val = getattr(payload, key, None)
        if val is None:
            continue
        set_setting(key, "true" if val else "false")
        changes.append(f"{key}={val}")
    if changes:
        log_action(
            db, admin, "admin.platform_updated",
            "Updated: " + ", ".join(changes), request,
        )
        db.commit()
    return admin_platform_settings(db, admin)


@app.post("/api/admin/users", response_model=UserOut, status_code=201, tags=["admin"])
def admin_create_user(
    payload: AdminCreateIn, db: Db, request: Request,
    admin: User = admin_permission("users.create"),
):
    """Create a user/developer/support/admin/super_admin — Super Admin only.

    ``users.create`` is Super-Admin-exclusive in ROLE_PERMISSIONS, so this
    single permission check already restricts the route to the Super Admin.
    """
    if db.query(User).filter(func.lower(User.email) == payload.email.lower()).first():
        raise HTTPException(409, "Email already registered")
    role = UserRole(payload.role)
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role=role,
        is_active=True,
        email_verified=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_action(
        db, admin, "admin.user_created",
        f"Created {user.email} as {role.value}", request,
    )
    # log_action only stages the row — commit it so the audit entry survives.
    db.commit()
    return UserOut.model_validate(user)


@app.get("/api/admin/findings", tags=["admin"])
def admin_list_findings(
    db: Db, _: User = admin_permission("audit_logs.read"), limit: int = 100
):
    """Platform-wide recent findings across all scans (Admin + Super Admin)."""
    rows = (
        db.query(Finding, Scan.target, User.email)
        .join(Scan, Finding.scan_id == Scan.id)
        .join(User, Scan.owner_id == User.id)
        .order_by(Finding.id.desc())
        .limit(min(limit, 500))
        .all()
    )
    return [
        {
            "id": f.id, "rule_id": f.rule_id, "title": f.title,
            "severity": f.severity, "confidence": f.confidence,
            "file": f.file, "line": f.line, "status": f.status,
            "scan_target": target, "owner_email": email,
        }
        for f, target, email in rows
    ]


@app.get("/api/health", tags=["meta"])
def health(db: Db):
    database_engine = "unknown"
    admin_exists = False
    super_admin_exists = False
    try:
        admin_exists = (
            db.query(User).filter(User.role == UserRole.ADMIN).first() is not None
        )
        super_admin_exists = (
            db.query(User).filter(User.role == UserRole.SUPER_ADMIN).first() is not None
        )
        if db.bind is not None:
            database_engine = db.bind.dialect.name
    except Exception:
        pass  # health stays up even if the DB is briefly unreachable
    redis_state = "disabled"
    if settings.REDIS_URL:
        try:
            r = redis_client_module.client()
            redis_state = "ok" if r is not None else "error"
            if r is not None:
                r.ping()
        except Exception:
            redis_state = "error"
    jobs_state: dict = {"enabled": False}
    try:
        jobs_state = {"enabled": bool(settings.REDIS_URL) and redis_state == "ok",
                      **jobs_queue.queue_depths()}
    except Exception:
        pass
    # Safe database provenance: the full HOSTNAME only (never credentials,
    # port, database name or user) so operators can see which provider — and,
    # for Supabase poolers, which project ref — the deployment actually talks
    # to; plus a one-row probe on the hottest table so drifted schemas surface
    # here instead of as 500s. Column drift itself is repaired by
    # db._reconcile_columns() on cold start.
    db_host = ""
    try:
        from urllib.parse import urlsplit
        db_host = urlsplit(settings.DATABASE_URL).hostname or ""
    except Exception:
        db_host = ""
    schema_probe = "ok"
    try:
        db.execute(text("SELECT 1 FROM scans LIMIT 1"))
    except Exception:
        schema_probe = "error"
    import re as _re
    _reason = settings.DATABASE_URL_ERROR if settings.DATABASE_URL_FAILED else ""
    # the public reason must not leak which project/host the DSN points at —
    # keep the error class + message; full detail stays in server logs
    _reason = _re.sub(r"@[^\s:/?#]+", "@<db-host>", _reason)
    _reason = _re.sub(r"[\w\-]+\.(?:pooler\.supabase\.com|supabase\.co)", "<db-host>", _reason)
    config_warnings = []
    if settings.DATABASE_URL_FAILED:
        config_warnings.append("database_fallback")
    if not (settings.SECRET_KEY or "").strip():
        config_warnings.append("secret_key_unset")
    if not settings.smtp_configured:
        config_warnings.append("smtp_unconfigured")
    if not settings.PUBLIC_ORIGIN:
        config_warnings.append("public_origin_unset")
    return {
        "status": "ok",
        "version": settings.VERSION,
        "engine": ENGINE_VERSION,
        "rules": len(RULES),
        "database_engine": database_engine,
        "database_fallback": bool(settings.DATABASE_URL_FAILED),
        "database_fallback_reason": _reason,
        "config_warnings": config_warnings,
        "database_host_domain": db_host,
        "schema_probe": schema_probe,
        "redis": redis_state,
        "background_jobs": jobs_state,
        "admin_exists": admin_exists,
        "super_admin_exists": super_admin_exists,
        "bootstrap_configured": bool((settings.ADMIN_PASSWORD or "").strip()),
        "bootstrap_email_configured": bool((settings.ADMIN_EMAIL or "").strip()),
        "time": datetime.now(timezone.utc).isoformat(),
    }


# --------------------------------------------------------------------------- #
# demo user
# --------------------------------------------------------------------------- #
DEMO_EMAIL = "demo@aegis.dev"
DEMO_PASSWORD = "aegis-demo-2024"


def _ensure_env_account(email: str, password: str, name: str, role: UserRole) -> None:
    """Idempotently create/promote a bootstrap account with ``role``.

    The env vars are the recovery source of truth: a missing account is
    created; an existing one is activated and its password hash is repaired
    when it differs. We never *downgrade* an account that already holds a
    higher role — e.g. a SUPER_ADMIN is left as SUPER_ADMIN when only the
    ADMIN bootstrap runs.
    """
    email = email.strip().strip('"').strip("'").strip().lower()
    password = password.strip().strip('"').strip("'").strip()
    if not email or "@" not in email or not password:
        return
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            db.add(User(
                email=email,
                full_name=(name or "Admin").strip() or "Admin",
                hashed_password=hash_password(password),
                role=role,
                is_active=True,
                email_verified=True,
                onboarding_completed=True,
            ))
        else:
            # never downgrade a higher-tier role
            if role == UserRole.SUPER_ADMIN or user.role != UserRole.SUPER_ADMIN:
                if user.role != role:
                    user.role = role
            user.is_active = True
            user.email_verified = True
            if not verify_password(password, user.hashed_password):
                user.hashed_password = hash_password(password)
        db.commit()
    except IntegrityError:
        db.rollback()  # concurrent cold start already created the account
    finally:
        db.close()


def ensure_admin_from_env() -> None:
    """Guarantee the configured bootstrap accounts exist (production).

    ADMIN_EMAIL / ADMIN_PASSWORD create or promote an ADMIN (the common case).
    SUPER_ADMIN_EMAIL / SUPER_ADMIN_PASSWORD create or promote the platform
    SUPER_ADMIN — set these to make ``amansaiyed.dev@gmail.com`` the owner.
    All values come from the server environment only (Vercel → Settings →
    Environment Variables); they are never committed to the repo. Remove them
    after recovering if panel password changes should persist. No-op without a
    password.
    """
    # ADMIN_PASSWORD alone is enough (the common case): the account then
    # defaults to admin@aegis.dev. Values pasted into a hosting dashboard
    # often carry surrounding quotes or whitespace — strip them. The Super
    # Admin email is never defaulted; it must be set explicitly.
    admin_email = (
        (settings.ADMIN_EMAIL or "").strip().strip('"').strip("'").strip().lower()
        or "admin@aegis.dev"
    )
    _ensure_env_account(
        admin_email, settings.ADMIN_PASSWORD, settings.ADMIN_NAME, UserRole.ADMIN
    )
    _ensure_env_account(
        settings.SUPER_ADMIN_EMAIL, settings.SUPER_ADMIN_PASSWORD,
        settings.SUPER_ADMIN_NAME, UserRole.SUPER_ADMIN,
    )


def seed_demo() -> None:
    """Create one demo account per role (and one analysed project for the admin)
    so the login screen can show which account belongs to which role."""
    db = SessionLocal()
    try:
        created_admin = False
        admin = db.query(User).filter(User.email == DEMO_EMAIL).first()
        if not admin:
            admin = User(email=DEMO_EMAIL, full_name="Demo Analyst",
                         hashed_password=hash_password(DEMO_PASSWORD), role=UserRole.ADMIN)
            db.add(admin)
            db.commit()
            db.refresh(admin)
            created_admin = True

        # one walkthrough account per non-admin role (idempotent)
        for email, name, role in (
            ("user@aegis.dev", "Demo User", UserRole.USER),
            ("developer@aegis.dev", "Demo Developer", UserRole.DEVELOPER),
            ("support@aegis.dev", "Demo Support", UserRole.SUPPORT),
        ):
            if not db.query(User).filter(User.email == email).first():
                db.add(User(email=email, full_name=name,
                            hashed_password=hash_password(DEMO_PASSWORD), role=role,
                            onboarding_completed=True))
        db.commit()

        if created_admin:
            project = Project(name="Vulnerable Shop", slug="vulnerable-shop", owner_id=admin.id,
                              description="Reference Flask storefront used to benchmark the engine.")
            db.add(project)
            db.commit()
            db.refresh(project)

            sample = BASE_DIR.parent / "samples" / "vulnerable-app"
            if sample.exists():
                result = scan_path(sample)
                persist_scan(db, result, target="samples/vulnerable-app",
                             kind="archive", owner=admin, project_id=project.id)
    except IntegrityError:
        db.rollback()  # concurrent cold start already created the demo data
    finally:
        db.close()


@app.exception_handler(404)
async def not_found_handler(request: Request, exc: HTTPException):
    """Custom cosmic 404 page for web paths; JSON stays JSON under /api/."""
    detail = exc.detail if isinstance(getattr(exc, "detail", None), str) else "Not Found"
    if request.url.path.startswith("/api"):
        return JSONResponse({"detail": detail}, status_code=404)
    return HTMLResponse(_cache_busted("404.html", _asset_version()), status_code=404)


def _asset_version() -> str:
    """Deploy-unique asset version for cache busting.

    Vercel injects VERCEL_GIT_COMMIT_SHA into the serverless environment, so
    every production deploy gets fresh asset URLs; local/dev falls back to
    the app version. Combined with the 1-hour edge cache on /static/* this
    closes the "stale bundle after deploy" window: new commit -> new query
    param -> cache miss on every changed asset.
    """
    sha = os.environ.get("VERCEL_GIT_COMMIT_SHA", "")
    return sha[:12] if sha else settings.VERSION


@lru_cache(maxsize=32)
def _cache_busted(filename: str, version: str) -> str:
    """Rewrite /static/ asset references to /static/...?v=<version>.

    Idempotent: the pattern requires the file extension to be immediately
    followed by a quote, so a reference that already carries a query string
    (?v=...) cannot match again. Only the URL changes — never file contents.
    """
    text = (STATIC_DIR / filename).read_text(encoding="utf-8")
    return re.sub(
        r"(/static/[A-Za-z0-9_./-]+\.(?:js|css|png|svg|jpe?g|ico|webp))(?=[\"'])",
        rf"\1?v={version}",
        text,
    )


# --------------------------------------------------------------------------- #
# static dashboard
# --------------------------------------------------------------------------- #
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def landing():
        """Public landing page; the working dashboard lives at /app."""
        return _cache_busted("landing.html", _asset_version())

    @app.get("/app", response_class=HTMLResponse, include_in_schema=False)
    def app_shell():
        return _cache_busted("index.html", _asset_version())

    @app.get("/app/{page:path}", response_class=HTMLResponse, include_in_schema=False)
    def app_shell_page(page: str):
        """Deep links for the role dashboards (/app/admin, /app/developer, …)."""
        return _cache_busted("index.html", _asset_version())

    @app.get("/auth/callback", response_class=HTMLResponse, include_in_schema=False)
    def auth_callback_shell():
        """OAuth landing route (the Supabase-style redirectTo target,
        …/auth/callback). The SPA shell completes sign-in from the one-time
        exchange code (?otc=) or shows ?oauth_error=, exactly as on /app.
        The authorization-code flow's server callback — where Google
        actually redirects with ?code&state — remains
        /api/auth/oauth/{provider}/callback."""
        return _cache_busted("index.html", _asset_version())

    @app.get("/settings/ai-provider", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/settings/ai-provider/{page:path}", response_class=HTMLResponse, include_in_schema=False)
    def ai_provider_settings_page(page: str = ""):
        """AI Provider Configuration (BYOK) — the SPA renders it and every
        /api/ai-provider/* call is scoped server-side to the signed-in user."""
        return _cache_busted("index.html", _asset_version())

    @app.get("/superadmin", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/superadmin/{page:path}", response_class=HTMLResponse, include_in_schema=False)
    def superadmin_shell(page: str = ""):
        """Super Admin console — only accounts with role=super_admin can use it."""
        return _cache_busted("superadmin.html", _asset_version())

    @app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/admin/{page:path}", response_class=HTMLResponse, include_in_schema=False)
    def admin_shell(page: str = ""):
        """Admin-only entry URL: the standalone Admin Panel (admin.html),
        separate from the main /app workspace. Only an account with
        role=admin can sign in there — the panel rejects other roles and
        clears their panel session, and every /api/admin/* endpoint
        independently returns 403 for non-admins."""
        return _cache_busted("admin.html", _asset_version())

    # ------------------------------------------------------------------ #
    # public SEO pages (single source: aegis/pages/, never under /static
    # so no duplicate URL paths exist)
    # ------------------------------------------------------------------ #
    PAGES_DIR = BASE_DIR / "pages"
    SEO_PAGES = ("features", "how-it-works", "security-guide", "about", "contact", "trust", "documentation")

    # ------------------------------------------------------------------ #
    # legal pages (public, no login; semantic HTML, versioned)           #
    # ------------------------------------------------------------------ #
    @app.get("/terms", response_class=HTMLResponse, include_in_schema=False)
    def terms_page():
        return _cache_busted("terms.html", _asset_version())

    @app.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
    def privacy_page():
        return _cache_busted("privacy.html", _asset_version())

    @app.get("/robots.txt", include_in_schema=False)
    def robots_txt():
        return Response(
            (PAGES_DIR / "robots.txt").read_text(encoding="utf-8"),
            media_type="text/plain; charset=utf-8",
        )

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap_xml():
        return Response(
            (PAGES_DIR / "sitemap.xml").read_text(encoding="utf-8"),
            media_type="application/xml; charset=utf-8",
        )

    for _page in SEO_PAGES:

        def _make(name: str):
            def handler():
                return HTMLResponse((PAGES_DIR / f"{name}.html").read_text(encoding="utf-8"))
            handler.__name__ = f"seo_{name.replace('-', '_')}"
            return handler

        app.add_api_route(
            f"/{_page}", _make(_page), methods=["GET"], include_in_schema=False,
            response_class=HTMLResponse,
        )


    @app.get("/demo", response_class=HTMLResponse, include_in_schema=False)
    def demo_page():
        """Public interactive sample demo (labelled sample data)."""
        return (PAGES_DIR / "demo.html").read_text(encoding="utf-8")


    @app.get("/api", response_class=HTMLResponse, include_in_schema=False)
    @app.get("/api-product", response_class=HTMLResponse, include_in_schema=False)
    def api_product_page():
        """API product landing page. Exact-match routes only — every
        /api/* path remains a JSON API endpoint."""
        return (PAGES_DIR / "api.html").read_text(encoding="utf-8")


# Import-time bootstrap: guarantees schema + seeds on runtimes (Vercel) that
# do not execute ASGI lifespan hooks. Idempotent — lifespan is a no-op after.
bootstrap()
