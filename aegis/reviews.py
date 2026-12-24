"""Human developer review workflow (Layer C).

This is the platform's core differentiator: a beginner is not left alone with
an automated scan report. They can ask a real Developer to verify the findings,
and every verdict is attributed to that Developer and timestamped.

Three rules are enforced here, not in the browser:

1. **Assignment is the authorization boundary.** Holding ``reviews.perform``
   lets a Developer work reviews *assigned to them* — it never grants sight of
   other people's source code. Every read re-checks the assignment.
2. **Automated and AI output can never mark itself verified.** Only a Developer
   verdict of ``verified`` / ``false_positive`` moves a finding into a
   ``human_*`` state, and it records who did it and when.
3. **Internal staff notes never reach the user.** The same rule the support
   ticket workflow already follows.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from .db import (
    Finding,
    FindingVerification,
    Project,
    REVIEW_STATE_LABELS,
    REVIEW_VERDICT_LABELS,
    ReviewMessage,
    ReviewRequest,
    Scan,
    HUMAN_VERIFICATION_LABELS,
    User,
    UserRole,
    new_id,
)

# Statuses a review may still move out of.
OPEN_STATES = ("requested", "assigned", "under_review", "additional_info_required")

# Which finding verification_state each Developer verdict produces.
_VERDICT_TO_STATE = {
    "verified": "human_verified",
    "false_positive": "human_false_positive",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def state_label(status: str) -> str:
    return REVIEW_STATE_LABELS.get(status, status.replace("_", " ").title())


def verdict_label(verdict: str) -> str:
    return REVIEW_VERDICT_LABELS.get(verdict, verdict.replace("_", " ").title())


def verification_label(state: str) -> str:
    return HUMAN_VERIFICATION_LABELS.get(state, state.replace("_", " ").title())


# --------------------------------------------------------------------------- #
# access rules — single source of truth, used by every route
# --------------------------------------------------------------------------- #
def is_platform_reviewer(user: User) -> bool:
    """Admin / Super Admin / Support — may see the queue and assign work."""
    return user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN, UserRole.SUPPORT)


def may_view(review: ReviewRequest, user: User) -> bool:
    """Who may READ this review request.

    The requester always may. The assigned Developer always may. Platform
    reviewers may. Any other Developer may NOT — being a Developer is not a
    licence to read arbitrary source code.
    """
    if review.requester_id == user.id:
        return True
    if review.assigned_developer_id and review.assigned_developer_id == user.id:
        return True
    return is_platform_reviewer(user)


def may_perform(review: ReviewRequest, user: User) -> bool:
    """Who may RECORD VERDICTS on this review — the assigned Developer only.

    Deliberately excludes Admin and Super Admin: platform administration is not
    the same act as technical verification, and the product promises that
    "human verified" means an authorized Developer actually reviewed the code.
    """
    return bool(
        user.role == UserRole.DEVELOPER
        and review.assigned_developer_id
        and review.assigned_developer_id == user.id
    )


def may_see_source(review: ReviewRequest, user: User) -> bool:
    """Who may see the source-code evidence attached to this review."""
    return may_perform(review, user)


# --------------------------------------------------------------------------- #
# reads
# --------------------------------------------------------------------------- #
def list_for_user(db: Session, user: User, *, limit: int = 100) -> list[ReviewRequest]:
    """Reviews this user is entitled to see, newest first."""
    q = db.query(ReviewRequest)
    if user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN, UserRole.SUPPORT):
        rows = q
    elif user.role == UserRole.DEVELOPER:
        rows = q.filter(
            (ReviewRequest.assigned_developer_id == user.id)
            | (ReviewRequest.requester_id == user.id)
        )
    else:
        rows = q.filter(ReviewRequest.requester_id == user.id)
    return rows.order_by(ReviewRequest.created_at.desc()).limit(limit).all()


def developer_queue(db: Session, user: User, *, limit: int = 100) -> list[ReviewRequest]:
    """The review requests assigned to this Developer, open ones first."""
    rows = (
        db.query(ReviewRequest)
        .filter(ReviewRequest.assigned_developer_id == user.id)
        .order_by(ReviewRequest.created_at.desc())
        .limit(limit)
        .all()
    )
    return sorted(rows, key=lambda r: (r.status == "completed", r.created_at), reverse=False)


def queue_counts(rows: list[ReviewRequest]) -> dict[str, int]:
    out = {k: 0 for k in ("requested", "assigned", "under_review",
                          "additional_info_required", "completed", "cancelled")}
    for r in rows:
        if r.status in out:
            out[r.status] += 1
    out["total"] = len(rows)
    out["open"] = sum(out[k] for k in OPEN_STATES if k in out)
    return out


def verifications_for(db: Session, review_id: str) -> dict[str, FindingVerification]:
    rows = db.query(FindingVerification).filter(
        FindingVerification.review_request_id == review_id
    ).all()
    return {v.finding_id: v for v in rows}


def verification_summary(db: Session, review: ReviewRequest) -> dict[str, int]:
    """How far through the findings the Developer has actually got."""
    total = db.query(Finding).filter(Finding.scan_id == review.scan_id).count()
    vs = db.query(FindingVerification).filter(
        FindingVerification.review_request_id == review.id
    ).all()
    reviewed = [v for v in vs if v.verdict != "not_reviewed"]
    return {
        "findings_total": total,
        "reviewed": len(reviewed),
        "verified": len([v for v in reviewed if v.verdict == "verified"]),
        "false_positive": len([v for v in reviewed if v.verdict == "false_positive"]),
        "needs_more_info": len([v for v in reviewed if v.verdict == "needs_more_info"]),
        "remaining": max(total - len(reviewed), 0),
    }


# --------------------------------------------------------------------------- #
# presentation
# --------------------------------------------------------------------------- #
def review_out(db: Session, r: ReviewRequest, *, include_summary: bool = True) -> dict[str, Any]:
    """Public shape of a review request. Contains no source code and no secrets."""
    scan = db.get(Scan, r.scan_id)
    project = db.get(Project, r.project_id) if r.project_id else None
    out: dict[str, Any] = {
        "id": r.id,
        "scan_id": r.scan_id,
        "project_id": r.project_id,
        "project_name": project.name if project else None,
        "scan_target": scan.target if scan else None,
        "scan_score": scan.score if scan else None,
        "scan_grade": scan.grade if scan else None,
        "requester_id": r.requester_id,
        "requester_name": r.requester.full_name if r.requester else None,
        "requester_email": r.requester.email if r.requester else None,
        "assigned_developer_id": r.assigned_developer_id,
        "developer_name": r.developer.full_name if r.developer else None,
        "developer_email": r.developer.email if r.developer else None,
        "status": r.status,
        "status_label": state_label(r.status),
        "is_open": r.status in OPEN_STATES,
        "question": r.question,
        "developer_summary": r.developer_summary,
        "created_at": _iso(r.created_at),
        "updated_at": _iso(r.updated_at),
        "assigned_at": _iso(r.assigned_at),
        "completed_at": _iso(r.completed_at),
    }
    if include_summary:
        out["progress"] = verification_summary(db, r)
    return out


def finding_for_review(f: Finding, v: FindingVerification | None, *,
                       include_code: bool) -> dict[str, Any]:
    """A finding as shown inside a review.

    ``include_code`` is False for anyone who is not the assigned Developer, so
    source snippets are never shipped to an unauthorized reader.
    """
    out: dict[str, Any] = {
        "id": f.id,
        "rule_id": f.rule_id,
        "title": f.title,
        "severity": f.severity,
        "confidence": f.confidence,
        "cwe": f.cwe,
        "owasp": f.owasp,
        "file": f.file,
        "line": f.line,
        "language": f.language,
        "message": f.message,
        "why": f.why,
        "fix_hint": f.fix_hint,
        "fix_example": f.fix_example,
        "references": f.references,
        "evidence": f.evidence if include_code else [],
        "code": f.code if include_code else None,
        "verification_state": f.verification_state,
        "verification_label": verification_label(f.verification_state),
        # the Developer's verdict on THIS finding, if they have recorded one
        "verdict": v.verdict if v else "not_reviewed",
        "verdict_label": verdict_label(v.verdict if v else "not_reviewed"),
        "review_notes": v.notes if v else None,
        "review_recommendation": v.recommendation if v else None,
        "severity_override": v.severity_override if v else None,
        "reviewed_at": _iso(v.updated_at) if v else None,
        "reviewed_by_name": v.reviewer.full_name if (v and v.reviewer) else None,
        # provenance of the verdict itself
        "verified_by_id": f.verified_by_id,
        "verified_at": _iso(f.verified_at),
    }
    return out


def message_out(m: ReviewMessage) -> dict[str, Any]:
    return {
        "id": m.id,
        "author_id": m.author_id,
        "author_name": m.author.full_name if m.author else None,
        "author_role": m.author_role,
        "body": m.body,
        "is_internal": m.is_internal,
        "created_at": _iso(m.created_at),
    }


def messages_for(r: ReviewRequest, *, include_internal: bool) -> list[dict[str, Any]]:
    return [
        message_out(m) for m in r.messages
        if include_internal or not m.is_internal
    ]


def finding_out_with_verification(f: Finding) -> dict[str, Any]:
    """Verification provenance attached to an ordinary finding response."""
    return {
        "verification_state": f.verification_state,
        "verification_label": verification_label(f.verification_state),
        "is_human_verified": f.verification_state == "human_verified",
        "verified_by_id": f.verified_by_id,
        "verified_at": _iso(f.verified_at),
    }


# --------------------------------------------------------------------------- #
# writes
# --------------------------------------------------------------------------- #
def create_request(db: Session, *, scan: Scan, requester: User, question: str) -> ReviewRequest:
    """Open a human review and mark the scan's findings as awaiting one."""
    review = ReviewRequest(
        id=new_id(),
        scan_id=scan.id,
        project_id=scan.project_id,
        requester_id=requester.id,
        status="requested",
        question=(question or "").strip(),
    )
    db.add(review)
    # Findings that only the rule engine produced now await a human. Anything
    # already human-verified keeps its verdict — re-review does not erase history.
    for f in db.query(Finding).filter(Finding.scan_id == scan.id).all():
        if f.verification_state in ("automated", "ai_suggested"):
            f.verification_state = "pending_human_review"
    db.flush()
    return review


def assign(db: Session, review: ReviewRequest, developer: User) -> ReviewRequest:
    review.assigned_developer_id = developer.id
    review.assigned_at = _utcnow()
    if review.status == "requested":
        review.status = "assigned"
    db.flush()
    return review


def record_verdict(
    db: Session,
    *,
    review: ReviewRequest,
    finding: Finding,
    reviewer: User,
    verdict: str,
    notes: str,
    recommendation: str,
    severity_override: str | None,
) -> FindingVerification:
    """Record (or update) one Developer verdict and apply it to the finding.

    This is the ONLY place in the platform that may set a ``human_*``
    verification state on a finding.
    """
    row = (
        db.query(FindingVerification)
        .filter(
            FindingVerification.review_request_id == review.id,
            FindingVerification.finding_id == finding.id,
        )
        .first()
    )
    if row is None:
        row = FindingVerification(
            id=new_id(), review_request_id=review.id,
            finding_id=finding.id, reviewer_id=reviewer.id,
        )
        db.add(row)

    row.reviewer_id = reviewer.id
    row.verdict = verdict
    row.notes = (notes or "").strip()
    row.recommendation = (recommendation or "").strip()
    row.severity_override = (severity_override or None)
    row.updated_at = _utcnow()

    state = _VERDICT_TO_STATE.get(verdict)
    if state:
        finding.verification_state = state
        finding.verified_by_id = reviewer.id
        finding.verified_at = _utcnow()
        # A confirmed false positive is reflected in the finding's own triage
        # status, which the dashboards and reports already read.
        if verdict == "false_positive":
            finding.status = "false-positive"
    elif verdict == "needs_more_info":
        finding.verification_state = "pending_human_review"
    db.flush()
    return row


def complete(db: Session, review: ReviewRequest, summary: str) -> ReviewRequest:
    """Close out the review. Findings nobody judged return to 'automated' so the
    platform never implies a human checked something they did not."""
    judged = {
        v.finding_id
        for v in db.query(FindingVerification)
        .filter(FindingVerification.review_request_id == review.id)
        .all()
        if v.verdict != "not_reviewed"
    }
    for f in db.query(Finding).filter(Finding.scan_id == review.scan_id).all():
        if f.id not in judged and f.verification_state == "pending_human_review":
            f.verification_state = "automated"
    review.status = "completed"
    review.developer_summary = (summary or "").strip()
    review.completed_at = _utcnow()
    db.flush()
    return review


def cancel(db: Session, review: ReviewRequest) -> ReviewRequest:
    for f in db.query(Finding).filter(Finding.scan_id == review.scan_id).all():
        if f.verification_state == "pending_human_review":
            f.verification_state = "automated"
    review.status = "cancelled"
    db.flush()
    return review


def add_message(
    db: Session, *, review: ReviewRequest, author: User, body: str, is_internal: bool
) -> ReviewMessage:
    msg = ReviewMessage(
        id=new_id(),
        review_request_id=review.id,
        author_id=author.id,
        author_role=author.role.value if hasattr(author.role, "value") else str(author.role),
        body=(body or "").strip(),
        is_internal=bool(is_internal),
    )
    db.add(msg)
    db.flush()
    return msg


def mark_retest_required(db: Session, finding_ids: list[str]) -> int:
    """After a rescan, findings a Developer had verified and that are now gone
    from the new scan are recorded as needing a retest rather than silently
    disappearing."""
    n = 0
    for fid in finding_ids:
        f = db.get(Finding, fid)
        if f is not None and f.verification_state == "human_verified":
            f.verification_state = "retest_required"
            n += 1
    db.flush()
    return n
