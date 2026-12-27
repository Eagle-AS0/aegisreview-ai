"""Request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------------------------------------------------------------- auth
class DeveloperProfileIn(BaseModel):
    """§17-C developer application profile — collected up front, attached to
    the pending request. Nothing here grants any permission by itself."""

    headline: str | None = Field(default=None, max_length=200)
    skills: str | None = Field(default=None, max_length=1000)
    expertise: str | None = Field(default=None, max_length=1000)
    experience_level: Literal["junior", "mid", "senior", "lead", "principal"] | None = None
    portfolio_url: str | None = Field(default=None, max_length=300)
    linkedin_url: str | None = Field(default=None, max_length=300)
    introduction: str | None = Field(default=None, max_length=2000)
    # Optional: catalog permissions the applicant is asking for (validated
    # server-side against DEVELOPER_PERMISSIONS; null = role defaults).
    requested_permissions: list[str] | None = Field(default=None, max_length=16)


class RegisterIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    # server-enforced legal consent (versions recorded server-side)
    accept_terms: bool = False
    # §17-C: public registration is User or Developer-application only.
    # "developer" creates a PENDING application (role stays user until a
    # Super Admin approves); "support"/"admin" can never be self-selected.
    role: Literal["user", "developer"] | None = None
    developer: DeveloperProfileIn | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    email: str
    full_name: str
    role: str
    phone: str | None = None
    bio: str | None = None
    # §17 profile fields (all optional, self-service)
    display_name: str | None = None
    organization: str | None = None
    country: str | None = None
    profession: str | None = None
    avatar: str | None = None
    headline: str | None = None
    skills: str | None = None
    expertise: str | None = None
    experience_level: str | None = None
    portfolio_url: str | None = None
    linkedin_url: str | None = None
    onboarding_completed: bool = False
    email_verified: bool = True
    # computed on the model: whether a usable password exists (OAuth-only
    # accounts carry a marker instead of a hash)
    has_password: bool = True
    # computed on the model: pending/approved/rejected/info_required/null
    developer_request_status: str | None = None
    # effective permissions (role defaults ± developer overrides; a
    # suspended developer is reduced to plain-user permissions)
    permissions: list[str] = []
    is_active: bool = True
    created_at: datetime | None = None


class ProfileIn(BaseModel):
    """PDF DFD Developer 4.0 + §17 — Update Profile.

    Ordinary profile fields only: permissions, roles, approval status and
    the onboarding flag are deliberately absent — a user can never change
    them through this endpoint.
    """

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    bio: str | None = Field(default=None, max_length=1000)
    display_name: str | None = Field(default=None, max_length=120)
    organization: str | None = Field(default=None, max_length=160)
    country: str | None = Field(default=None, max_length=80)
    profession: str | None = Field(default=None, max_length=120)
    avatar: str | None = Field(default=None, max_length=300_000)
    headline: str | None = Field(default=None, max_length=200)
    skills: str | None = Field(default=None, max_length=1000)
    expertise: str | None = Field(default=None, max_length=1000)
    experience_level: Literal["junior", "mid", "senior", "lead", "principal"] | None = None
    portfolio_url: str | None = Field(default=None, max_length=300)
    linkedin_url: str | None = Field(default=None, max_length=300)


class OnboardingIn(BaseModel):
    """§17-D guided first-time setup. Every field optional (progressive);
    ``account_type`` may still be chosen here by OAuth newcomers."""

    account_type: Literal["user", "developer"] | None = None
    # legal consent for OAuth-created accounts (first-login wizard) and
    # renewal after a material document update; versions recorded server-side
    accept_terms: bool | None = None
    display_name: str | None = Field(default=None, max_length=120)
    organization: str | None = Field(default=None, max_length=160)
    country: str | None = Field(default=None, max_length=80)
    profession: str | None = Field(default=None, max_length=120)
    avatar: str | None = Field(default=None, max_length=300_000)
    headline: str | None = Field(default=None, max_length=200)
    skills: str | None = Field(default=None, max_length=1000)
    expertise: str | None = Field(default=None, max_length=1000)
    experience_level: Literal["junior", "mid", "senior", "lead", "principal"] | None = None
    portfolio_url: str | None = Field(default=None, max_length=300)
    linkedin_url: str | None = Field(default=None, max_length=300)
    bio: str | None = Field(default=None, max_length=2000)
    requested_permissions: list[str] | None = Field(default=None, max_length=16)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UnlinkIdentityIn(BaseModel):
    provider: Literal["google", "github", "microsoft", "apple"]


class ReviewNoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class ApproveDeveloperIn(BaseModel):
    """Super Admin approval: optional granular permission subset + note.

    ``permissions=None`` approves with the full DEVELOPER role defaults;
    a list (possibly empty) approves with exactly that subset of the
    developer catalog. Unknown permission names are rejected (422).
    """
    permissions: list[str] | None = Field(default=None, max_length=16)
    note: str | None = Field(default=None, max_length=2000)


class DeveloperPermissionsIn(BaseModel):
    """Replace an approved developer's granular permission set."""
    permissions: list[str] = Field(default_factory=list, max_length=16)
    reason: str | None = Field(default=None, max_length=2000)


class SuspendDeveloperIn(BaseModel):
    """Optional reason shown to the developer on suspend/revoke."""
    reason: str | None = Field(default=None, max_length=2000)


class AdminUserUpdate(BaseModel):
    """Admin user management: role, activation, name, password reset."""

    role: Literal["user", "admin", "developer", "support", "super_admin"] | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    # Admin-initiated password reset (no email infrastructure in this stack,
    # so the admin sets a new temporary password directly). Never echoed back.
    password: str | None = Field(default=None, min_length=8, max_length=128)


class AdminCreateIn(BaseModel):
    """Super-Admin created account (email + temporary password + role)."""

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["user", "developer", "support", "admin", "super_admin"] = "user"


class PlatformSettingsIn(BaseModel):
    """Super-Admin platform toggles (persisted to platform_settings)."""

    registration_allowed: bool | None = None
    ai_enabled: bool | None = None
    maintenance_mode: bool | None = None


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------------------------------------------------------------- scans
class SnippetIn(BaseModel):
    code: str = Field(min_length=1)
    filename: str = "snippet.py"
    language: str | None = None
    project_id: str | None = None


class RepoScanIn(BaseModel):
    url: str = Field(min_length=8, max_length=300)
    project_id: str | None = None
    include_tests: bool = False


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    rule_id: str
    title: str
    severity: str
    confidence: str
    cwe: str
    owasp: str
    file: str
    language: str
    line: int
    column: int
    code: str
    message: str
    why: str
    fix_hint: str
    fix_example: str
    vuln_example: str
    fingerprint: str
    status: str
    note: str | None = None
    tags: list[str] = []
    references: list[str] = []
    evidence: list[dict[str, Any]] = []
    # Human-verification provenance (Layer C). "automated" findings come from
    # the deterministic engine; only a real Developer verdict can ever set a
    # human_* state. AI output is always "ai_suggested" — never "verified".
    # Where the finding came from, derived from the rule id: AEGIS-DEPS-* is
    # the dependency analyser; everything else is the static rule scanner.
    # AI-assisted output is never a Finding row — it lives in ai_recommendations
    # and is always rendered as a separate, labelled "AI suggestion" panel.
    source: str = "static"
    source_label: str = "Static scanner"
    verification_state: str = "automated"
    verification_label: str = "Detected (automated)"
    is_human_verified: bool = False
    verified_by_id: str | None = None
    verified_at: datetime | None = None

    @classmethod
    def from_orm_finding(cls, f) -> "FindingOut":
        out = cls.model_validate(f)
        out.tags = f.tags
        out.references = f.references
        out.evidence = f.evidence
        from ..reviews import verification_label
        # dependency-analyser findings carry the AEGIS-DEPS-* rule id; very old
        # rows may still store the unprefixed DEPS-* form, accept both.
        if f.rule_id.startswith("AEGIS-DEPS") or f.rule_id.startswith("DEPS-"):
            out.source = "dependency"
            out.source_label = "Dependency analysis"
        out.verification_state = f.verification_state or "automated"
        out.verification_label = verification_label(out.verification_state)
        out.is_human_verified = out.verification_state == "human_verified"
        out.verified_by_id = f.verified_by_id
        out.verified_at = f.verified_at
        return out


class FindingLiteOut(BaseModel):
    """One row of the cross-scan findings list — the columns the UI list
    renders, without the heavy detail fields (why/fix/evidence/examples).
    ``GET /api/findings`` returns these in one grouped query; the old UI
    fetched up to nine full ``ScanDetail`` responses to build the same list."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    scan_id: str
    scan_target: str
    rule_id: str
    title: str
    severity: str
    confidence: str
    cwe: str
    file: str
    language: str
    line: int
    status: str
    verification_state: str = "automated"


class ScanSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    target: str
    source_kind: str
    status: str
    score: int
    grade: str
    verdict: str
    risk_points: float
    n_critical: int
    n_high: int
    n_medium: int
    n_low: int
    n_info: int
    files_scanned: int
    lines_scanned: int
    duration_ms: int
    engine_version: str
    created_at: datetime
    project_id: str | None = None


class ScanDetail(ScanSummary):
    findings: list[FindingOut] = []
    rule_breakdown: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}


class TriageIn(BaseModel):
    status: Literal["open", "fixed", "ignored", "false-positive"] | None = None
    note: str | None = None


# ---------------------------------------------------------------- projects
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = None
    language: str | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    slug: str
    description: str | None
    language: str | None
    created_at: datetime
    latest_score: int | None = None
    latest_grade: str | None = None
    scan_count: int = 0
    open_findings: int = 0
    assigned_to_id: str | None = None
    assigned_to_name: str | None = None


class ProjectAssignIn(BaseModel):
    """Admin action: assign (or unassign with null) a developer to a project."""

    assigned_to_id: str | None = None


# ---------------------------------------------------------------- misc
class RuleOut(BaseModel):
    id: str
    title: str
    severity: str
    cwe: str
    owasp: str
    languages: list[str]
    why: str
    fix_hint: str
    tags: list[str]


class StatsOut(BaseModel):
    total_scans: int
    avg_score: int
    trend: list[dict[str, Any]]
    by_severity: dict[str, int]
    top_rules: list[dict[str, Any]]
    languages: dict[str, int]
    rules_available: int
    files_scanned: int
    remediation: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------- support tickets (PDF M4)
class TicketIn(BaseModel):
    subject: str = Field(min_length=3, max_length=255)
    message: str = Field(min_length=1, max_length=5000)
    # optional BYOK workflow fields (default to a plain general request)
    category: Literal[
        "api_configuration", "invalid_api_key", "provider_connection",
        "model_configuration", "ai_review_failure", "account", "general",
    ] = "general"
    provider: str | None = Field(default=None, max_length=32)
    error_category: str | None = Field(default=None, max_length=32)


class TicketStatusIn(BaseModel):
    status: Literal["open", "responded", "forwarded", "closed"]


class TicketRespondIn(BaseModel):
    response: str = Field(min_length=1, max_length=5000)


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    subject: str
    message: str
    response: str | None = None
    status: str
    creator_id: str
    assigned_to_id: str | None = None
    creator_name: str | None = None
    creator_email: str | None = None
    assigned_to_name: str | None = None
    developer_id: str | None = None
    developer_name: str | None = None
    category: str = "general"
    error_category: str | None = None
    provider: str | None = None
    resolution_notes: str | None = None
    created_at: datetime
    updated_at: datetime | None = None


class TicketMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ticket_id: str
    author_id: str | None = None
    author_role: str
    author_name: str | None = None
    body: str
    is_internal: bool = False
    created_at: datetime


# ---------------------------------------------------------------- notifications (PDF M14)
class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    message: str
    is_read: bool
    scan_id: str | None = None
    created_at: datetime


# ---------------------------------------------------------------- supported languages (PDF M15)
class LanguageIn(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9+#._ -]+$")
    file_extensions: str = Field(default="", max_length=255)
    enabled: bool = True


class LanguageUpdate(BaseModel):
    enabled: bool | None = None
    file_extensions: str | None = Field(default=None, max_length=255)


class LanguageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    file_extensions: str
    enabled: bool
    engine_supported: bool = True
    created_at: datetime | None = None


# ---------------------------------------------------------------- reports (PDF M13)
class ReportIn(BaseModel):
    format: Literal["html", "markdown", "json", "sarif", "pdf"] = "html"


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    scan_id: str
    title: str
    format: str
    created_at: datetime


# ---------------------------------------------------------------- health scores (PDF M11)
class HealthScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    scan_id: str
    score: int
    grade: str
    computed_at: datetime


# ---------------------------------------------------------------- AI recommendations (PDF M10)
class AIReviewIn(BaseModel):
    consent: bool = False


class AIRecommendationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    scan_id: str
    title: str
    message: str
    severity: str
    file: str
    line: int
    source: str
    provider: str | None = None
    model: str | None = None
    fix_example: str | None = None
    # False for every AI suggestion: only the deterministic engine verifies.
    verified: bool = False
    created_at: datetime


# ------------------------------------------- AI provider configuration (BYOK)
class AIProviderConfigIn(BaseModel):
    """Save/replace the caller's OWN AI provider configuration.

    ``api_key`` is write-only: it is accepted here, encrypted server-side and
    never returned by any endpoint. Omit it to keep the stored key while
    changing the model or provider.
    """

    provider: str = Field(min_length=1, max_length=32)
    api_key: str | None = Field(default=None, max_length=400)
    model: str = Field(default="", max_length=128)
    custom_base_url: str | None = Field(default=None, max_length=512)
    is_enabled: bool = True


class AIProviderTestIn(BaseModel):
    """Test a provider connection.

    ``api_key`` is optional: when omitted, the caller's stored key is used, so
    a saved configuration can be re-tested without re-entering the secret.
    """

    provider: str | None = Field(default=None, max_length=32)
    api_key: str | None = Field(default=None, max_length=400)
    model: str | None = Field(default=None, max_length=128)
    custom_base_url: str | None = Field(default=None, max_length=512)


class TicketMessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    is_internal: bool = False


class TicketCategoryIn(BaseModel):
    """Ticket creation extended for the BYOK support workflow."""

    subject: str = Field(min_length=3, max_length=255)
    message: str = Field(min_length=1, max_length=5000)
    category: Literal[
        "api_configuration", "invalid_api_key", "provider_connection",
        "model_configuration", "ai_review_failure", "account", "general",
    ] = "general"
    provider: str | None = Field(default=None, max_length=32)
    error_category: str | None = Field(default=None, max_length=32)

# ---------------------------------------------------------------- api keys (v1)


class ApiKeyCreateIn(BaseModel):
    name: str = Field(default="API key", min_length=1, max_length=120)


class ApiKeyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    key_prefix: str
    usage_count: int = 0
    last_used_at: datetime | None = None
    revoked: bool = False
    created_at: datetime | None = None


class ApiKeyCreatedOut(ApiKeyOut):
    api_key: str  # plaintext secret — returned once at creation, never stored

# ------------------------------------------------- human developer review (Layer C)


class ReviewRequestIn(BaseModel):
    """A user asking a real Developer to verify their scan's findings."""
    question: str = Field(default="", max_length=4000)


class ReviewAssignIn(BaseModel):
    developer_id: str = Field(min_length=1, max_length=32)


class ReviewMessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    # Internal notes are staff-only and never returned to the requester.
    is_internal: bool = False


class FindingVerdictIn(BaseModel):
    """A Developer's assessment of one finding."""
    verdict: Literal["verified", "false_positive", "needs_more_info", "not_reviewed"]
    notes: str = Field(default="", max_length=4000)
    recommendation: str = Field(default="", max_length=4000)
    severity_override: Literal["critical", "high", "medium", "low", "info"] | None = None


class ReviewCompleteIn(BaseModel):
    summary: str = Field(default="", max_length=8000)


class ReviewStatusIn(BaseModel):
    """Target status for a review, with optional note/summary (role-checked)."""
    status: Literal[
        "under_review", "additional_info_required", "fix_suggested",
        "fix_submitted", "verification_in_progress", "resolved", "reopened",
    ]
    note: str = Field(default="", max_length=4000)
    summary: str = Field(default="", max_length=8000)


class ReviewRequestOut(BaseModel):
    id: str
    scan_id: str
    project_id: str | None = None
    project_name: str | None = None
    scan_target: str | None = None
    scan_score: int | None = None
    scan_grade: str | None = None
    requester_id: str
    requester_name: str | None = None
    requester_email: str | None = None
    assigned_developer_id: str | None = None
    developer_name: str | None = None
    developer_email: str | None = None
    status: str
    status_label: str
    is_open: bool = True
    question: str = ""
    developer_summary: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    assigned_at: str | None = None
    completed_at: str | None = None
    progress: dict[str, int] | None = None


class ReviewMessageOut(BaseModel):
    id: str
    author_id: str | None = None
    author_name: str | None = None
    author_role: str = "user"
    body: str
    is_internal: bool = False
    created_at: str | None = None
