"""Database models. SQLite by default; PostgreSQL via DATABASE_URL."""

from __future__ import annotations

import enum
import json
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    func,
    inspect,
    text,
)
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm.exc import DetachedInstanceError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class UserRole(str, enum.Enum):
    """Platform roles. Stored in the DB as member *names*.

    SUPER_ADMIN is the platform owner with every permission (see
    ROLE_PERMISSIONS). ADMIN is a day-to-day operator holding a strict subset.
    DEVELOPER / SUPPORT / USER are the lower tiers. Authorization is always
    enforced server-side from this column in ``security.py`` — the browser
    never asserts role or permissions.
    """

    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    DEVELOPER = "developer"
    SUPPORT = "support"
    USER = "user"


# --------------------------------------------------------------------------- #
# Role-based access control (RBAC)
# --------------------------------------------------------------------------- #
# Canonical platform permission set. Every Admin-only API in aegis/api/app.py
# verifies the caller's role + permissions against this list via
# security.require_permission — never trusting anything sent by the browser.
ALL_PERMISSIONS: list[str] = [
    "users.read", "users.create", "users.update", "users.delete", "users.suspend",
    "projects.read", "projects.manage", "projects.delete",
    "scans.read", "scans.manage",
    "reports.read",
    "tickets.manage",
    "api.customers.manage", "api.keys.manage", "api.usage.read",
    "platform.settings.manage",
    "audit_logs.read",
    # --- BYOK AI provider configuration --------------------------------- #
    # Own configuration: every account manages ONLY its own provider + key.
    "ai.config.own",
    # Sanitized diagnostics (provider/model/error CATEGORY — never key
    # material) for staff helping a user with an AI configuration problem.
    "ai.diagnostics.read",
    # Work an AI-configuration support request end to end.
    "tickets.ai_support",
    # Escalate a ticket to a Developer and record resolution notes.
    "tickets.assign",
    # --- Human developer review (Layer C) -------------------------------- #
    # Ask a real Developer to verify the findings of one's OWN scan. Every
    # account holds this; ownership of the scan is what actually scopes it.
    "reviews.request.own",
    # Perform verification on review requests explicitly ASSIGNED to the
    # caller. Holding this permission alone never grants sight of source code
    # or of unassigned reviews — the assignment is checked per request.
    "reviews.perform",
    # See the whole review queue and assign Developers to review requests.
    "reviews.manage",
]

ROLE_PERMISSIONS: dict[str, list[str]] = {
    UserRole.SUPER_ADMIN.value: list(ALL_PERMISSIONS),
    # ADMIN is the day-to-day operator. It holds every permission it needs
    # to run the platform (this preserves the app's pre-existing admin
    # behaviour), but three things stay Super-Admin-exclusive: creating new
    # accounts (users.create), managing API customers (api.customers.manage),
    # and granting/revoking the ADMIN and SUPER_ADMIN roles themselves.
    #
    # NOTE: no admin-tier role holds a permission that returns a user's raw AI
    # API key. That capability does not exist anywhere in this platform.
    UserRole.ADMIN.value: [
        "users.read", "users.update", "users.delete", "users.suspend",
        "projects.read", "projects.manage", "projects.delete",
        "scans.read", "scans.manage",
        "reports.read",
        "tickets.manage", "tickets.ai_support", "tickets.assign",
        "api.keys.manage", "api.usage.read",
        "platform.settings.manage",
        "audit_logs.read",
        "ai.config.own", "ai.diagnostics.read",
        "reviews.request.own", "reviews.perform", "reviews.manage",
    ],
    # Support handles user and Developer assistance issues, including AI
    # configuration tickets. It sees sanitized diagnostics only.
    UserRole.SUPPORT.value: [
        "tickets.manage", "tickets.ai_support", "tickets.assign",
        "ai.diagnostics.read", "ai.config.own",
        "users.read", "audit_logs.read",
        # Support may see the review queue (metadata only, never source code)
        # to answer "who is reviewing this?". Verification itself is out of
        # scope for Support; routing reviews is admin-tier (reviews.manage).
        "reviews.request.own",
    ],
    # Developer helps users configure and troubleshoot their AI integrations:
    # assigned technical issues + sanitized diagnostics. Never raw keys.
    UserRole.DEVELOPER.value: [
        "projects.read", "projects.manage", "scans.read", "scans.manage", "reports.read",
        "tickets.ai_support", "ai.diagnostics.read", "ai.config.own",
        # The core differentiator: a Developer performs human verification on
        # reviews assigned to them — and only those.
        "reviews.perform", "reviews.request.own",
    ],
    # A normal user manages their own AI configuration and nothing else.
    # A normal user manages their own AI configuration and may ask for human
    # review of their OWN scans. Nothing else.
    UserRole.USER.value: ["ai.config.own", "reviews.request.own"],
}


def permissions_for_role(role_value: str) -> set[str]:
    """Permissions granted to a role (by its stored string value)."""
    return set(ROLE_PERMISSIONS.get(role_value, []))


# Granular developer permission catalog: exactly the DEVELOPER role
# defaults. Developer approval / permission-management endpoints validate
# selections against this set; per-user overrides layer on top of it.
DEVELOPER_PERMISSIONS: list[str] = list(ROLE_PERMISSIONS[UserRole.DEVELOPER.value])


def _apply_permission_overrides(base: set[str], overrides) -> set[str]:
    """Apply grant/revoke override rows (objects with .permission/.effect)."""
    out = set(base)
    for row in overrides or []:
        if row.effect == "grant":
            out.add(row.permission)
        elif row.effect == "revoke":
            out.discard(row.permission)
    return out


def effective_permissions(db, user: "User | None") -> set[str]:
    """Effective permission set for a user, with a live session.

    Role defaults, adjusted for Developers by (a) suspension — a suspended
    developer drops to plain-USER permissions (their own AI config and own
    review requests keep working; every developer-restricted capability is
    denied) — and (b) per-user grant/revoke override rows written by Super
    Admin approval/permission management. Super Admin always holds all.
    """
    if user is None:
        return set()
    role_value = user.role.value if hasattr(user.role, "value") else str(user.role)
    if role_value == UserRole.SUPER_ADMIN.value:
        return set(ALL_PERMISSIONS)
    base = permissions_for_role(role_value)
    if db is None or role_value != UserRole.DEVELOPER.value:
        return base
    req = db.query(DeveloperRequest).filter_by(user_id=user.id).first()
    if req is not None and req.status == "suspended":
        return permissions_for_role(UserRole.USER.value)
    rows = db.query(UserPermission).filter_by(user_id=user.id).all()
    return _apply_permission_overrides(base, rows)


def user_permissions(user: "User | None", db=None) -> set[str]:
    """Effective permission set for a user (Super Admin always has all).

    Without a session this is the role-default set (back-compat for pure
    callers/tests); pass ``db`` for developer overrides/suspension.
    """
    if user is None:
        return set()
    if db is not None:
        return effective_permissions(db, user)
    role_value = user.role.value if hasattr(user.role, "value") else str(user.role)
    if role_value == UserRole.SUPER_ADMIN.value:
        return set(ALL_PERMISSIONS)
    return permissions_for_role(role_value)


class ScanStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETE = "complete"
    FAILED = "failed"


class TicketStatus(str, enum.Enum):
    """PDF §4.1.6 enum: Open, Responded, Forwarded, Closed."""

    OPEN = "open"
    RESPONDED = "responded"
    FORWARDED = "forwarded"
    CLOSED = "closed"


# Support ticket categories. The AI-configuration categories drive the
# Developer / Support BYOK support workflow: they are routable and let staff
# see the *class* of an AI problem without ever seeing a user's API key.
TICKET_CATEGORIES: dict[str, str] = {
    "api_configuration": "AI provider configuration",
    "invalid_api_key": "Invalid API key report",
    "provider_connection": "Provider connection problem",
    "model_configuration": "Model configuration problem",
    "ai_review_failure": "AI review failure",
    "account": "Account issue",
    "general": "General support request",
}
AI_TICKET_CATEGORIES: tuple[str, ...] = (
    "api_configuration", "invalid_api_key", "provider_connection",
    "model_configuration", "ai_review_failure",
)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.USER)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # profile fields from PDF §4.1.2 (users): phone, bio (reset_token omitted —
    # password reset needs an email service; admin password reset provided instead)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    # e-mail verification (opt-in via REQUIRE_EMAIL_VERIFICATION; existing
    # accounts default to verified). OAuth sign-ins are provider-verified.
    email_verified: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    # --- §17 onboarding profile (all optional, self-service only) --------
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    organization: Mapped[str | None] = mapped_column(String(160), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    profession: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # inline data-URL image (validated + size-capped in the API layer)
    avatar: Mapped[str | None] = mapped_column(Text, nullable=True)
    # --- §17 developer application profile --------------------------------
    headline: Mapped[str | None] = mapped_column(String(200), nullable=True)
    skills: Mapped[str | None] = mapped_column(Text, nullable=True)
    expertise: Mapped[str | None] = mapped_column(Text, nullable=True)
    experience_level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    portfolio_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # guided first-time setup: False → the SPA routes to the onboarding
    # wizard once; completed/skipped accounts never see it again
    onboarding_completed: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false")
    # session management: bumped on password change/reset/logout-everywhere;
    # tokens carry the epoch they were issued at and die on mismatch
    session_epoch: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    developer_request = relationship(
        "DeveloperRequest", back_populates="user", uselist=False,
        cascade="all, delete-orphan", foreign_keys="DeveloperRequest.user_id",
    )

    @property
    def has_password(self) -> bool:
        """OAuth-only accounts hold an unknowable random hash but never set
        one themselves; the settings page uses this to decide whether the
        password-change form and identity unlinking are available."""
        return bool(self.hashed_password) and not self.hashed_password.startswith("oauth-no-password$")

    @property
    def developer_request_status(self) -> str | None:
        try:
            req = self.developer_request
        except DetachedInstanceError:
            # serialized outside a session (e.g. the OAuth exchange) — the
            # status column set is what matters there, not this convenience
            return None
        return req.status if req is not None else None

    permission_overrides = relationship(
        "UserPermission", back_populates="user", foreign_keys="UserPermission.user_id",
        cascade="all, delete-orphan",
    )

    @property
    def permissions(self) -> list[str]:
        """Effective permissions for serialization (UserOut.permissions).

        Relationship-based twin of ``effective_permissions``: role defaults
        ± per-user overrides, with a suspended developer reduced to
        plain-user permissions. Falls back to role defaults when detached
        from a session (e.g. serialized right after an OAuth exchange).
        """
        role_value = self.role.value if hasattr(self.role, "value") else str(self.role)
        if role_value == UserRole.SUPER_ADMIN.value:
            return sorted(ALL_PERMISSIONS)
        base = permissions_for_role(role_value)
        try:
            if role_value == UserRole.DEVELOPER.value:
                req = self.developer_request
                if req is not None and req.status == "suspended":
                    return sorted(permissions_for_role(UserRole.USER.value))
                base = _apply_permission_overrides(base, self.permission_overrides)
        except DetachedInstanceError:
            pass
        return sorted(base)

    projects = relationship(
        "Project", back_populates="owner", foreign_keys="Project.owner_id",
        cascade="all, delete-orphan",
    )
    identities = relationship(
        "UserIdentity", back_populates="user", cascade="all, delete-orphan",
    )


class UserIdentity(Base):
    """Link between a local user and an OAuth provider account.

    (provider, provider_sub) is unique — one social account maps to exactly
    one local user, which prevents duplicate account creation.
    """

    __tablename__ = "user_identities"
    __table_args__ = (UniqueConstraint("provider", "provider_sub", name="uq_provider_sub"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    # ondelete CASCADE mirrors the ORM cascade on User.identities so raw SQL
    # deletes and ORM deletes end in the same state on both SQLite and PG.
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    provider_sub: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user = relationship("User", back_populates="identities")


class DeveloperRequest(Base):
    """§17 controlled developer onboarding.

    Selecting "Developer" at signup NEVER grants the role: the account is
    created as a plain user and this application row records the pending
    request. Only a Super Admin approval moves the user to DEVELOPER.
    Lifecycle: pending → approved | rejected | info_required
    (rejected / info_required may be edited + resubmitted → pending);
    approved ↔ suspended (Super Admin suspend/reactivate); approved or
    suspended → revoked (role withdrawn; the user may re-apply → pending).
    """

    __tablename__ = "developer_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    # JSON-encoded list of catalog permissions the applicant asked for
    # (null = no preference → the DEVELOPER role defaults). The approving
    # Super Admin may grant any subset at approval time.
    requested_permissions: Mapped[str | None] = mapped_column(Text, nullable=True)
    # reviewer note — rejection reason or the additional information asked for
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # ondelete SET NULL: deleting a reviewer must not orphan the application
    # record (there is no ORM relationship to cascade this today).
    reviewed_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="developer_request", foreign_keys=[user_id])


class UserPermission(Base):
    """Per-user granular permission override (one grant or revoke per row).

    Role defaults come from ROLE_PERMISSIONS; a row here is one explicit
    adjustment for one user, written ONLY by Super Admin developer
    management endpoints (approve / assign / revoke) — never from client
    input. The effective set is ``effective_permissions(db, user)``.
    """

    __tablename__ = "user_permissions"
    __table_args__ = (UniqueConstraint("user_id", "permission", name="uq_user_permission"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    permission: Mapped[str] = mapped_column(String(64), index=True)
    effect: Mapped[str] = mapped_column(String(10))  # grant | revoke
    granted_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="permission_overrides", foreign_keys=[user_id])


class DeveloperApprovalEvent(Base):
    """Append-only audit trail of developer-application lifecycle actions.

    One row per submitted / approved / rejected / info_required /
    suspended / reactivated / permissions_updated / revoked / resubmitted
    transition, with the acting admin (or the applicant) and the reason /
    permission selection where applicable. Complements system_logs (which
    carries the free-text action log) with a request-scoped history.
    """

    __tablename__ = "developer_approval_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    request_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("developer_requests.id", ondelete="CASCADE"), index=True
    )
    actor_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(40), index=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON object
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True)


class LegalConsent(Base):
    """Server-side record of legal-document acceptance (Terms + Privacy).

    Append-only audit log: one row per acceptance event. Versions come from
    aegis/legal.py; consent_method ∈ {signup, oauth_onboarding, renewal}.
    Written only by the server on an authenticated/registration path —
    there is no endpoint that lets a user write another user's row, and no
    personal data beyond the user id is stored. Existing users registered
    before this feature simply have no rows yet (they are never blocked
    from login); the current-version check is exposed via
    GET /api/auth/consent so the UI can request renewal where appropriate.
    """

    __tablename__ = "consent_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    terms_version: Mapped[str] = mapped_column(String(16))
    privacy_version: Mapped[str] = mapped_column(String(16))
    consent_method: Mapped[str] = mapped_column(String(24), default="signup")
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    user = relationship("User", foreign_keys=[user_id])


class PasswordResetToken(Base):
    """Server-side single-use enforcement for password-reset links (§17-B).

    The reset JWT carries signature + expiry; this row carries revocation:
    a link is consumable exactly once and dies at the reset or on a newer
    request for the same account.
    """

    __tablename__ = "password_reset_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    # ondelete CASCADE: outstanding reset links die with the account (the ORM
    # has no User→PasswordResetToken relationship, so the DB must own this).
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OAuthCode(Base):
    """Single-use short-lived exchange code handed to the browser after a
    successful OAuth callback (keeps tokens out of URL fragments)."""

    __tablename__ = "oauth_codes"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (UniqueConstraint("owner_id", "slug", name="uq_project_owner_slug"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str | None] = mapped_column(String(50), nullable=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Developer dashboard: an admin assigns a developer to review this project
    assigned_to_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    owner = relationship("User", back_populates="projects", foreign_keys=[owner_id])
    scans = relationship(
        "Scan", back_populates="project", cascade="all, delete-orphan", order_by="Scan.created_at.desc()"
    )

    @property
    def latest_scan(self) -> "Scan | None":
        return self.scans[0] if self.scans else None


class Scan(Base):
    """One analysis run over a snippet, file, archive or directory."""

    __tablename__ = "scans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True
    )
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    target: Mapped[str] = mapped_column(String(512))          # filename / repo / "snippet"
    source_kind: Mapped[str] = mapped_column(String(32), default="snippet")  # snippet|upload|repo
    status: Mapped[ScanStatus] = mapped_column(Enum(ScanStatus), default=ScanStatus.COMPLETE)

    score: Mapped[int] = mapped_column(Integer, default=100)
    grade: Mapped[str] = mapped_column(String(4), default="A+")
    verdict: Mapped[str] = mapped_column(String(64), default="Clean")
    risk_points: Mapped[float] = mapped_column(Integer, default=0)
    n_critical: Mapped[int] = mapped_column(Integer, default=0)
    n_high: Mapped[int] = mapped_column(Integer, default=0)
    n_medium: Mapped[int] = mapped_column(Integer, default=0)
    n_low: Mapped[int] = mapped_column(Integer, default=0)
    n_info: Mapped[int] = mapped_column(Integer, default=0)
    files_scanned: Mapped[int] = mapped_column(Integer, default=0)
    lines_scanned: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    engine_version: Mapped[str] = mapped_column(String(16), default="2.0.0")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    project = relationship("Project", back_populates="scans")
    findings = relationship(
        "Finding", back_populates="scan", cascade="all, delete-orphan", order_by="Finding.id"
    )
    project_files = relationship(
        "ProjectFile", back_populates="scan", cascade="all, delete-orphan"
    )

    @property
    def counts(self) -> dict[str, int]:
        return {
            "critical": self.n_critical,
            "high": self.n_high,
            "medium": self.n_medium,
            "low": self.n_low,
            "info": self.n_info,
        }


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"), index=True)
    rule_id: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(255))
    severity: Mapped[str] = mapped_column(String(16), index=True)
    confidence: Mapped[str] = mapped_column(String(16), default="high")
    cwe: Mapped[str] = mapped_column(String(32), default="")
    owasp: Mapped[str] = mapped_column(String(64), default="")
    file: Mapped[str] = mapped_column(String(512), default="snippet")
    language: Mapped[str] = mapped_column(String(32), default="unknown")
    line: Mapped[int] = mapped_column(Integer, default=1)
    column: Mapped[int] = mapped_column(Integer, default=1)
    code: Mapped[str] = mapped_column(Text, default="")
    message: Mapped[str] = mapped_column(Text, default="")
    why: Mapped[str] = mapped_column(Text, default="")
    fix_hint: Mapped[str] = mapped_column(Text, default="")
    fix_example: Mapped[str] = mapped_column(Text, default="")
    vuln_example: Mapped[str] = mapped_column(Text, default="")
    fingerprint: Mapped[str] = mapped_column(String(32), index=True, default="")
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    references_json: Mapped[str] = mapped_column(Text, default="[]")
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")

    # triage state (survives rescans via fingerprint)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|fixed|ignored|false-positive
    # Provenance of this finding — never conflated. "automated" means the rule
    # engine produced it; "ai_suggested" means a model suggested it. Only a
    # real Developer acting on an assigned review may set the human_* states.
    # See HUMAN_VERIFICATION_STATES.
    verification_state: Mapped[str] = mapped_column(String(24), default="automated", index=True)
    verified_by_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verified_by = relationship("User", foreign_keys=[verified_by_id])
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    scan = relationship("Scan", back_populates="findings")

    @property
    def tags(self) -> list[str]:
        try:
            return json.loads(self.tags_json or "[]")
        except json.JSONDecodeError:
            return []

    @property
    def references(self) -> list[str]:
        try:
            return json.loads(self.references_json or "[]")
        except json.JSONDecodeError:
            return []

    @property
    def evidence(self) -> list[dict]:
        try:
            return json.loads(self.evidence_json or "[]")
        except json.JSONDecodeError:
            return []


# --------------------------------------------------------------------------- #
# Human developer review — the platform's core differentiator
#
# Automated scanning (Layer A) and AI suggestions (Layer B) never mark a
# finding as confirmed. Only a real, authorized Developer acting on an
# explicitly assigned ReviewRequest (Layer C) can do that, and every verdict
# is attributed, timestamped and auditable.
# --------------------------------------------------------------------------- #

# Lifecycle of a human review request.
REVIEW_STATES: tuple[str, ...] = (
    "requested",                  # user asked for human verification
    "assigned",                   # an admin put a Developer on it
    "under_review",               # the Developer is actively working it
    "additional_info_required",   # the Developer needs more from the user
    "fix_suggested",              # the Developer recommended a fix
    "fix_submitted",              # the user applied the fix and reported back
    "verification_in_progress",   # the Developer is verifying the submitted fix
    "resolved",                   # the Developer verified the fix worked
    "reopened",                   # verification failed — back to the Developer
    "completed",                  # the review finished without a fix loop
    "cancelled",                  # withdrawn by the user
)
OPEN_REVIEW_STATES: tuple[str, ...] = (
    "requested", "assigned", "under_review", "additional_info_required",
    "fix_suggested", "fix_submitted", "verification_in_progress", "reopened",
)
REVIEW_STATE_LABELS: dict[str, str] = {
    "requested": "Review Requested",
    "assigned": "Assigned",
    "under_review": "Under Review",
    "additional_info_required": "Additional Information Required",
    "fix_suggested": "Fix Suggested",
    "fix_submitted": "Fix Submitted",
    "verification_in_progress": "Verification in Progress",
    "resolved": "Resolved",
    "reopened": "Reopened",
    "completed": "Completed",
    "cancelled": "Cancelled",
}

# Allowed review-status transitions, enforced server-side. Terminal states
# (completed, cancelled, resolved) leave only via the explicit reopen path.
REVIEW_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "requested": ("assigned", "under_review", "cancelled"),
    "assigned": ("under_review", "additional_info_required", "fix_suggested",
                 "cancelled"),
    "under_review": ("additional_info_required", "fix_suggested",
                     "verification_in_progress", "completed", "cancelled"),
    "additional_info_required": ("under_review", "fix_suggested", "fix_submitted",
                                 "cancelled"),
    "fix_suggested": ("fix_submitted", "under_review", "verification_in_progress",
                      "completed", "cancelled"),
    "fix_submitted": ("verification_in_progress", "resolved", "reopened",
                      "fix_suggested"),
    "verification_in_progress": ("resolved", "reopened", "fix_suggested",
                                 "completed"),
    "reopened": ("fix_suggested", "verification_in_progress", "resolved",
                 "under_review", "cancelled"),
    # terminal — no exits except completed->resolved handled below
    "completed": (),
    "cancelled": (),
    "resolved": (),
}

# What a Developer may conclude about a single finding. "verified" and
# "false_positive" are the only two that change a finding's verification_state.
REVIEW_VERDICTS: tuple[str, ...] = (
    "verified", "false_positive", "needs_more_info", "not_reviewed",
)
REVIEW_VERDICT_LABELS: dict[str, str] = {
    "verified": "Verified",
    "false_positive": "False Positive",
    "needs_more_info": "Needs More Information",
    "not_reviewed": "Not Reviewed",
}

# How a finding came to exist, and whether a human confirmed it. Automated
# and AI output can never reach a human_* state on their own.
HUMAN_VERIFICATION_STATES: tuple[str, ...] = (
    "automated",                # produced by the deterministic rule engine
    "ai_suggested",             # suggested by the user's own AI provider
    "pending_human_review",     # included in an open review request
    "human_verified",           # a Developer confirmed it is a real issue
    "human_false_positive",     # a Developer determined it is not a real issue
    "retest_required",          # a fix was applied and must be re-scanned
)
HUMAN_VERIFICATION_LABELS: dict[str, str] = {
    "automated": "Detected (automated)",
    "ai_suggested": "AI Suggested (unverified)",
    "pending_human_review": "Pending Human Review",
    "human_verified": "Verified by Developer",
    "human_false_positive": "False Positive (confirmed by Developer)",
    "retest_required": "Retest Required",
}


class ReviewRequest(Base):
    """A user asking a real Developer to verify the findings of one scan."""

    __tablename__ = "review_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(ForeignKey("scans.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    requester_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assigned_developer_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="requested", index=True)
    # the user's own words: what they want checked, in beginner-friendly terms
    question: Mapped[str] = mapped_column(Text, default="")
    # the Developer's overall conclusion when completing the review
    developer_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    requester = relationship("User", foreign_keys=[requester_id])
    developer = relationship("User", foreign_keys=[assigned_developer_id])
    verifications = relationship(
        "FindingVerification", back_populates="review_request",
        cascade="all, delete-orphan", order_by="FindingVerification.created_at.asc()",
    )
    messages = relationship(
        "ReviewMessage", back_populates="review_request",
        cascade="all, delete-orphan", order_by="ReviewMessage.created_at.asc()",
    )


class FindingVerification(Base):
    """One Developer's verdict on one finding within one review request.

    The unique constraint makes a verdict per finding per review idempotent —
    re-reviewing updates the existing record instead of stacking duplicates.
    """

    __tablename__ = "finding_verifications"
    __table_args__ = (
        UniqueConstraint("review_request_id", "finding_id", name="uq_verification_per_review"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    review_request_id: Mapped[str] = mapped_column(
        ForeignKey("review_requests.id", ondelete="CASCADE"), index=True
    )
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verdict: Mapped[str] = mapped_column(String(24), default="not_reviewed")
    # the Developer's technical assessment — why this is / is not a real issue
    notes: Mapped[str] = mapped_column(Text, default="")
    # concrete, beginner-readable guidance on what to change
    recommendation: Mapped[str] = mapped_column(Text, default="")
    severity_override: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    review_request = relationship("ReviewRequest", back_populates="verifications")
    reviewer = relationship("User", foreign_keys=[reviewer_id])


class ReviewMessage(Base):
    """Conversation on a review request.

    ``is_internal`` notes are staff-only and are never returned to the user —
    the same rule already applied to support tickets.
    """

    __tablename__ = "review_messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    review_request_id: Mapped[str] = mapped_column(
        ForeignKey("review_requests.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    author_role: Mapped[str] = mapped_column(String(16), default="user")
    body: Mapped[str] = mapped_column(Text, default="")
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    review_request = relationship("ReviewRequest", back_populates="messages")
    author = relationship("User", foreign_keys=[author_id])


class ProjectMessage(Base):
    """One message in a project's user <-> assigned-developer conversation.

    The chat is strictly project-scoped: only the project owner, the Developer
    assigned to that project, and platform administrators may read it. A
    message is "read" when a participant other than its author fetches the
    thread (read_at stamped then), which drives unread indicators without any
    client-side bookkeeping.
    """

    __tablename__ = "project_messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    sender_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    sender_role: Mapped[str] = mapped_column(String(16), default="user")
    body: Mapped[str] = mapped_column(Text, default="")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    sender = relationship("User", foreign_keys=[sender_id])
    project = relationship("Project", foreign_keys=[project_id])


# --------------------------------------------------------------------------- #
# RBAC + platform configuration
# --------------------------------------------------------------------------- #
class RolePermission(Base):
    """RBAC grant: a role holds a permission. Seeded from ROLE_PERMISSIONS."""

    __tablename__ = "role_permissions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    role: Mapped[str] = mapped_column(String(16), index=True)
    permission: Mapped[str] = mapped_column(String(64), index=True)


class PlatformSetting(Base):
    """Persisted platform toggles managed by the Super Admin."""

    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


# --------------------------------------------------------------------------- #
# platform tables (PDF Chapter 4 / TOC entities)
# --------------------------------------------------------------------------- #
class SupportTicket(Base):
    """PDF §4.1.6 support_tickets: subject, message, response, status enum.

    Extended for the BYOK support workflow: tickets carry a ``category`` (so
    API-configuration issues can be routed), a sanitized ``error_category``,
    and can be escalated to a Developer via ``developer_id``.
    """

    __tablename__ = "support_tickets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    creator_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    assigned_to_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Developer escalation: technical investigation of an AI configuration issue
    developer_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    subject: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    response: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[TicketStatus] = mapped_column(
        Enum(TicketStatus), default=TicketStatus.OPEN
    )
    # api_configuration | invalid_api_key | provider_connection |
    # model_configuration | ai_review_failure | account | general
    category: Mapped[str] = mapped_column(String(32), default="general", server_default="general")
    # sanitized provider error class, e.g. invalid_api_key — never a key
    error_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # the user's provider at the time of reporting (a label, never the secret)
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    creator = relationship("User", foreign_keys=[creator_id])
    assigned_to = relationship("User", foreign_keys=[assigned_to_id])
    developer = relationship("User", foreign_keys=[developer_id])
    messages = relationship(
        "TicketMessage", cascade="all, delete-orphan",
        order_by="TicketMessage.created_at",
    )


class SystemNotification(Base):
    """PDF analysis_notifications: user, related review, title, message, is_read."""

    __tablename__ = "system_notifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    scan_id: Mapped[str | None] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(100))
    message: Mapped[str] = mapped_column(String(500))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class SystemLog(Base):
    """PDF §4.1.7 system_logs: actor, action, details, ip address."""

    __tablename__ = "system_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    actor_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16), default="")
    action: Mapped[str] = mapped_column(String(80))
    details: Mapped[str] = mapped_column(Text, default="")
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    actor = relationship("User", foreign_keys=[actor_id])


class ProjectFile(Base):
    """PDF §4.1.10 project_files: upload metadata.

    The uploaded payload itself is analysed in a temp directory and discarded
    (privacy + disk safety); only metadata is retained. PDF columns for
    code_quality/documentation/performance scans are omitted because the engine
    performs a single security review — flagged in docs/REQUIREMENTS_AUDIT.md.
    """

    __tablename__ = "project_files"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    file_name: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(100), default="")
    programming_language: Mapped[str | None] = mapped_column(String(100), nullable=True)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)
    upload_type: Mapped[str] = mapped_column(String(16), default="file")  # file|zip
    analysis_status: Mapped[str] = mapped_column(String(50), default="complete")
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )

    scan = relationship("Scan", back_populates="project_files")


class Report(Base):
    """PDF TOC/ER entity `reports`: history of generated review reports."""

    __tablename__ = "reports"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(255), default="")
    format: Mapped[str] = mapped_column(String(16), default="html")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class SupportedLanguage(Base):
    """PDF TOC/ER entity `supported_languages`, admin-managed."""

    __tablename__ = "supported_languages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    file_extensions: Mapped[str] = mapped_column(String(255), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )


class ScanJob(Base):
    """Background scan job.

    The DATABASE row is the source of truth (status, attempts, result link);
    Redis holds only the transient queue entry and per-job locks, so a Redis
    restart can never lose a job: the worker reconciles `queued` rows whose
    queue entry was lost, and stale `running` rows are requeued by heartbeat
    age. `dead` jobs exceeded their attempt budget and are kept for admin
    inspection until retention cleanup.
    """

    __tablename__ = "scan_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(24))                  # upload_zip | repo
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    owner_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # ondelete SET NULL: a project (or scan) may be deleted while a queued
    # job still references it — the job survives unlinked instead of killing
    # the delete with an FK violation.
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    target: Mapped[str] = mapped_column(String(512), default="")
    artifact_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    payload: Mapped[str] = mapped_column(Text, default="{}")       # JSON options
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    scan_id: Mapped[str | None] = mapped_column(
        ForeignKey("scans.id", ondelete="SET NULL"), nullable=True
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    owner = relationship("User")


class ApiKey(Base):
    """Customer API keys for the versioned /api/v1 product surface.

    Only a SHA-256 hash of the secret is stored; the plaintext key is
    shown once at creation time and is never retrievable afterwards.
    """

    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), default="API key")
    key_prefix: Mapped[str] = mapped_column(String(16), index=True)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    user = relationship("User", foreign_keys=[user_id])


class ApiRequestLog(Base):
    """One row per authenticated /api/v1 call (scan creates + reads)."""

    __tablename__ = "api_request_log"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    api_key_id: Mapped[str | None] = mapped_column(
        ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True, index=True
    )
    key_prefix: Mapped[str | None] = mapped_column(String(16), nullable=True)
    method: Mapped[str] = mapped_column(String(8), default="GET")
    path: Mapped[str] = mapped_column(String(255), default="")
    action: Mapped[str] = mapped_column(String(64), default="")
    scan_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    status_code: Mapped[int] = mapped_column(Integer, default=200)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class ProjectHealthScore(Base):
    """PDF TOC/ER entity `project_health_scores`: score history per project."""

    __tablename__ = "project_health_scores"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    score: Mapped[int] = mapped_column(Integer, default=100)
    grade: Mapped[str] = mapped_column(String(4), default="A+")
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


class AIRecommendation(Base):
    """PDF TOC/ER entity `ai_recommendations`: AI-review output per scan."""

    __tablename__ = "ai_recommendations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(
        ForeignKey("scans.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(255))
    message: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16), default="info")
    file: Mapped[str] = mapped_column(String(512), default="")
    line: Mapped[int] = mapped_column(Integer, default=0)
    # "ai" = a suggestion from the user's AI provider. "rule" = a verified
    # deterministic scanner finding. The UI always labels these differently;
    # an AI suggestion is never presented as a confirmed vulnerability.
    source: Mapped[str] = mapped_column(String(16), default="ai")  # ai|rule
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # remediation code example supplied by the model, shown as a suggestion
    fix_example: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )


# --------------------------------------------------------------------------- #
# Bring-your-own-key AI provider configuration
# --------------------------------------------------------------------------- #
class UserAIProviderConfig(Base):
    """A user's OWN AI provider API key (BYOK).

    Security invariants enforced by the API layer, not just this model:

    * ``encrypted_api_key`` holds a Fernet token. **Plaintext is never stored**
      — writes fail closed when no encryption secret is configured
      (see ``aegis/crypto.py``).
    * The key is decrypted only inside the AI-review and connection-test code
      paths, for the owning user only.
    * No endpoint returns ``encrypted_api_key`` or the decrypted key. The UI
      shows ``key_tail`` / ``key_mask`` only.
    * Admins, Super Admins, Developers and Support staff have **no** route that
      returns this column.
    """

    __tablename__ = "user_ai_provider_configs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True
    )
    provider: Mapped[str] = mapped_column(String(32))          # openai|openrouter|…
    custom_base_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    model: Mapped[str] = mapped_column(String(128), default="")

    encrypted_api_key: Mapped[str] = mapped_column(Text)       # Fernet token
    key_tail: Mapped[str] = mapped_column(String(8), default="")     # last 4 chars
    key_mask: Mapped[str] = mapped_column(String(64), default="")    # display mask
    key_fingerprint: Mapped[str] = mapped_column(String(64), default="")  # salted sha256

    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_test_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_error_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_success_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    user = relationship("User")


class AIConnectionTest(Base):
    """Sanitized record of one connection test — the troubleshooting history.

    Deliberately contains **no key material and no raw provider response**.
    This is the row Developers and Support are allowed to read when helping a
    user, so every column is safe by construction.
    """

    __tablename__ = "ai_connection_tests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128), default="")
    status: Mapped[str] = mapped_column(String(32))            # connected|invalid_api_key|…
    error_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_available: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    trigger: Mapped[str] = mapped_column(String(16), default="manual")  # manual|review|save
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    user = relationship("User")


class TicketMessage(Base):
    """One message on a support ticket thread (user ↔ support ↔ developer).

    Communication is a first-class part of the BYOK support workflow, so the
    thread is stored rather than overwriting a single ``response`` field.
    """

    __tablename__ = "ticket_messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    ticket_id: Mapped[str] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    author_role: Mapped[str] = mapped_column(String(16), default="user")
    body: Mapped[str] = mapped_column(Text)
    # internal notes are visible to staff only, never to the ticket creator
    is_internal: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )

    author = relationship("User")


# --------------------------------------------------------------------------- #
# engine / session — crash-proof initialization
# --------------------------------------------------------------------------- #
def _build_engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


def _fallback_database_url() -> str:
    # Serverless filesystems expose only the temp dir as writable; locally this
    # keeps the fallback file out of the repo directory as well.
    import tempfile

    return f"sqlite:///{tempfile.gettempdir()}/aegis-fallback.db"


def _redact(url: str) -> str:
    import re

    # never leak credentials into health output or logs
    return re.sub(r"(://[^:@/]+:)[^@]+@", r"\1***@", url)


def _init_engine() -> None:
    """Build the engine; a broken DATABASE_URL must never take the app down.

    Previously a malformed or unreachable database URL raised during module
    import (syntax error in the URL, missing driver, wrong password, host
    unreachable), which on serverless means the function dies before serving
    anything: 500 FUNCTION_INVOCATION_FAILED on every route. Instead we probe
    the connection once at import and, on failure, fall back to a writable
    SQLite database, remember the sanitized reason, and let /api/health
    report ``database_fallback`` — degraded and honestly labelled, not dead.
    """
    global engine, SessionLocal
    settings.DATABASE_URL_FAILED = False
    settings.DATABASE_URL_ERROR = ""
    try:
        engine = _build_engine(settings.DATABASE_URL)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        if not settings.DATABASE_URL.startswith("sqlite"):
            with engine.connect() as _conn:
                _conn.exec_driver_sql("SELECT 1")
    except Exception as exc:  # bad URL syntax, missing driver, auth, DNS, SSL
        settings.DATABASE_URL_FAILED = True
        settings.DATABASE_URL_ERROR = (
            f"{type(exc).__name__} connecting to {_redact(settings.DATABASE_URL)}: "
            f"{str(exc)[:140]}"
        )
        settings.DATABASE_URL = _fallback_database_url()
        engine = _build_engine(settings.DATABASE_URL)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    if settings.DATABASE_URL.startswith("sqlite"):
        # SQLite disables FKs by default; the new tables rely on ON DELETE CASCADE.
        from sqlalchemy import event

        @event.listens_for(engine, "connect")
        def _sqlite_foreign_keys(dbapi_conn, _record):  # pragma: no cover
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()


_init_engine()


def _reconcile_columns(eng=None) -> list[str]:
    """Generic additive column reconciliation between the ORM models and the
    live database.

    ``create_all`` creates missing *tables* but never alters an existing one,
    so any database provisioned by an earlier version silently drifts: new
    model columns (e.g. ``findings.verification_state``) are absent and every
    INSERT touching them fails with ``UndefinedColumn``. This compares every
    mapped table with the live schema and adds ONLY missing columns:

      * additive — no drops, no type changes, no table recreation, no resets;
      * added columns are nullable, so existing rows remain valid;
      * plain scalar Python defaults are backfilled once after the ADD;
      * idempotent — second run applies nothing;
      * safe under concurrent serverless cold starts (racing ALTERs surface
        as ProgrammingError and are retried by ``init_db``).

    Returns the list of "table.column" pairs it applied (empty when the
    schema already matches the models).
    """
    eng = eng if eng is not None else engine
    insp = inspect(eng)
    existing = set(insp.get_table_names())
    applied: list[str] = []
    with eng.begin() as conn:
        for tname, table in Base.metadata.tables.items():
            if tname not in existing:
                continue
            have = {c["name"] for c in insp.get_columns(tname)}
            for col in table.columns:
                if col.name in have:
                    continue
                ctype = col.type.compile(eng.dialect)
                conn.exec_driver_sql(
                    f'ALTER TABLE "{tname}" ADD COLUMN "{col.name}" {ctype}'
                )
                applied.append(f"{tname}.{col.name}")
                dflt = getattr(getattr(col, "default", None), "arg", None)
                if isinstance(dflt, (str, int, float, bool)) and not callable(dflt):
                    conn.execute(
                        text(f'UPDATE "{tname}" SET "{col.name}" = :v '
                             f'WHERE "{col.name}" IS NULL'),
                        {"v": dflt},
                    )
    if applied:
        # loud, structured: operators see exactly which drift was repaired
        for pair in applied:
            print(f"schema_reconcile applied {pair}", flush=True)
    return applied


def _ensure_indexes() -> None:
    """Performance indexes for the admin/overview query paths.

    ``create_all`` adds indexes only when a table is first created, so
    databases from earlier versions never gained these. IF NOT EXISTS is
    supported by both PostgreSQL and SQLite and is a no-op when present.
    """
    wanted = (
        ("users", "role", "ix_users_role"),
        ("scans", "status", "ix_scans_status"),
        ("support_tickets", "status", "ix_support_tickets_status"),
    )
    tables = set(inspect(engine).get_table_names())
    with engine.begin() as conn:
        for table, column, name in wanted:
            if table not in tables:
                continue
            try:
                conn.exec_driver_sql(
                    f'CREATE INDEX IF NOT EXISTS "{name}" ON "{table}" ("{column}")'
                )
            except ProgrammingError:
                pass  # concurrent cold start created it first


def _seed_role_permissions() -> None:
    """Idempotently populate role_permissions from ROLE_PERMISSIONS."""
    db = SessionLocal()
    try:
        if db.query(RolePermission).count() > 0:
            return
        db.add_all([
            RolePermission(role=role, permission=perm)
            for role, perms in ROLE_PERMISSIONS.items()
            for perm in perms
        ])
        db.commit()
    except ProgrammingError:
        db.rollback()  # concurrent cold start beat us to it
    finally:
        db.close()


# --------------------------------------------------------------------------- #
# platform settings (Super-Admin managed toggles, persisted in Postgres)
# --------------------------------------------------------------------------- #
DEFAULT_PLATFORM_SETTINGS: dict[str, str] = {
    "registration_allowed": "true",
    "ai_enabled": "false",
    "maintenance_mode": "false",
}


def get_setting(key: str, default: str | None = None) -> str:
    try:
        with SessionLocal() as sdb:
            row = sdb.get(PlatformSetting, key)
            if row is not None:
                return row.value
    except Exception:
        pass
    return DEFAULT_PLATFORM_SETTINGS.get(key, default if default is not None else "")


def set_setting(key: str, value: str) -> None:
    with SessionLocal() as sdb:
        row = sdb.get(PlatformSetting, key)
        if row is None:
            sdb.add(PlatformSetting(key=key, value=value))
        else:
            row.value = value
        sdb.commit()


def _enable_rls_on_public_tables(conn) -> int:
    """Enable RLS on every PostgreSQL public-schema table that lacks it.

    PostgreSQL only (SQLite has no RLS concept — returns 0 immediately).
    Mirrors the production migration
    ``20261227080558_aegis_rls_enable_all_public_tables``: tables created
    by ``create_all`` on a fresh database would otherwise sit in the
    PostgREST-exposed ``public`` schema with RLS off until a migration
    runs. Idempotent — only tables missing RLS are altered, so the
    steady-state cost is a single catalog query per ``init_db`` call.
    Deliberately no FORCE ROW LEVEL SECURITY and no policies: the backend
    is the authorization layer (on Supabase it connects as postgres, a
    BYPASSRLS role), while anon/authenticated stay deny-by-default.
    Returns the number of tables altered.
    """
    if conn.dialect.name != "postgresql":
        return 0
    preparer = conn.dialect.identifier_preparer
    rows = conn.execute(text(
        "SELECT c.relname FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') "
        "AND NOT c.relrowsecurity "
        "ORDER BY c.relname"
    )).all()
    for (name,) in rows:
        conn.exec_driver_sql(
            f"ALTER TABLE public.{preparer.quote(name)} ENABLE ROW LEVEL SECURITY"
        )
    return len(rows)


def init_db() -> None:
    """Create tables and apply additive migrations.

    Idempotent and safe to call from concurrent serverless cold starts: two
    instances initialising the same fresh database can race on CREATE/ALTER,
    which surfaces as a ProgrammingError — re-inspect and retry.
    """
    last: ProgrammingError | None = None
    for attempt in range(3):
        try:
            Base.metadata.create_all(bind=engine)
            _ensure_schema()
            _reconcile_columns()
            _ensure_indexes()
            _seed_role_permissions()
            return
        except ProgrammingError as exc:  # duplicate DDL from a racing instance
            last = exc
            time.sleep(0.5 * (attempt + 1))
    raise last  # type: ignore[misc]


def _ensure_schema() -> None:
    """Additive, idempotent migrations for databases created by earlier versions.

    ``create_all`` only creates missing tables/columns on fresh installs; it
    never alters an existing table. This fills the gaps without touching data:
      * users.phone / users.bio            (PDF §4.1.2 profile fields)
      * users.role capacity for the       DEVELOPER/SUPPORT roles
        (older SQLite columns are VARCHAR(5) — length is unenforced there;
         older PostgreSQL columns may be a native enum type or a short VARCHAR)
    """
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    if "users" not in tables:
        return

    cols = {c["name"]: c for c in insp.get_columns("users")}
    with engine.begin() as conn:
        if "phone" not in cols:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN phone VARCHAR(32)")
        if "bio" not in cols:
            conn.exec_driver_sql("ALTER TABLE users ADD COLUMN bio TEXT")
        if "email_verified" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE users ADD COLUMN email_verified BOOLEAN NOT NULL DEFAULT TRUE"
            )

        # --- §17 onboarding profile + session management (additive) --------
        for name, ddl in (
            ("display_name", "ALTER TABLE users ADD COLUMN display_name VARCHAR(120)"),
            ("organization", "ALTER TABLE users ADD COLUMN organization VARCHAR(160)"),
            ("country", "ALTER TABLE users ADD COLUMN country VARCHAR(80)"),
            ("profession", "ALTER TABLE users ADD COLUMN profession VARCHAR(120)"),
            ("avatar", "ALTER TABLE users ADD COLUMN avatar TEXT"),
            ("headline", "ALTER TABLE users ADD COLUMN headline VARCHAR(200)"),
            ("skills", "ALTER TABLE users ADD COLUMN skills TEXT"),
            ("expertise", "ALTER TABLE users ADD COLUMN expertise TEXT"),
            ("experience_level", "ALTER TABLE users ADD COLUMN experience_level VARCHAR(40)"),
            ("portfolio_url", "ALTER TABLE users ADD COLUMN portfolio_url VARCHAR(300)"),
            ("linkedin_url", "ALTER TABLE users ADD COLUMN linkedin_url VARCHAR(300)"),
            ("onboarding_completed",
             "ALTER TABLE users ADD COLUMN onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE"),
            ("session_epoch",
             "ALTER TABLE users ADD COLUMN session_epoch INTEGER NOT NULL DEFAULT 0"),
        ):
            if name not in cols:
                conn.exec_driver_sql(ddl)

        # Developer dashboard: additive migration for the project assignment
        if "projects" in tables:
            pcols = {c["name"] for c in insp.get_columns("projects")}
            if "assigned_to_id" not in pcols:
                conn.exec_driver_sql(
                    "ALTER TABLE projects ADD COLUMN assigned_to_id VARCHAR(32)"
                )

        if engine.dialect.name == "postgresql":
            role_col = cols.get("role")
            role_type = role_col["type"] if role_col else None
            # native enum type created before DEVELOPER/SUPPORT existed?
            labels = conn.exec_driver_sql(
                "SELECT t.typname, e.enumlabel "
                "FROM pg_type t "
                "JOIN pg_enum e ON t.oid = e.enumtypid "
                "JOIN pg_attribute a ON a.atttypid = t.oid "
                "WHERE a.attrelid = 'users'::regclass AND a.attname = 'role'"
            ).fetchall()
            if labels:
                typname = labels[0][0]
                have = {row[1] for row in labels}
                for label in ("DEVELOPER", "SUPPORT", "SUPER_ADMIN"):
                    if label not in have:
                        # PG 12+ allows this in a transaction; the new label
                        # must not be *used* until after commit (it isn't).
                        conn.exec_driver_sql(
                            f"ALTER TYPE \"{typname}\" ADD VALUE IF NOT EXISTS '{label}'"
                        )
            elif role_type is not None and getattr(role_type, "length", None) is not None:
                if (role_type.length or 0) < 9:
                    conn.exec_driver_sql(
                        "ALTER TABLE users ALTER COLUMN role TYPE VARCHAR(16)"
                    )

        # --- v2.2.0 BYOK: support ticket workflow columns -------------------
        if "support_tickets" in tables:
            tcols = {c["name"] for c in insp.get_columns("support_tickets")}
            for name, ddl in (
                ("developer_id", "ALTER TABLE support_tickets ADD COLUMN developer_id VARCHAR(32)"),
                ("category", "ALTER TABLE support_tickets ADD COLUMN category VARCHAR(32) DEFAULT 'general'"),
                ("error_category", "ALTER TABLE support_tickets ADD COLUMN error_category VARCHAR(32)"),
                ("provider", "ALTER TABLE support_tickets ADD COLUMN provider VARCHAR(32)"),
                ("resolution_notes", "ALTER TABLE support_tickets ADD COLUMN resolution_notes TEXT"),
                ("resolved_at", "ALTER TABLE support_tickets ADD COLUMN resolved_at TIMESTAMP"),
            ):
                if name not in tcols:
                    conn.exec_driver_sql(ddl)

        # --- v2.2.0 BYOK: AI recommendation provenance ----------------------
        if "ai_recommendations" in tables:
            acols = {c["name"] for c in insp.get_columns("ai_recommendations")}
            for name, ddl in (
                ("provider", "ALTER TABLE ai_recommendations ADD COLUMN provider VARCHAR(32)"),
                ("model", "ALTER TABLE ai_recommendations ADD COLUMN model VARCHAR(128)"),
                ("fix_example", "ALTER TABLE ai_recommendations ADD COLUMN fix_example TEXT"),
                ("verified", "ALTER TABLE ai_recommendations ADD COLUMN verified BOOLEAN DEFAULT FALSE"),
            ):
                if name not in acols:
                    conn.exec_driver_sql(ddl)
