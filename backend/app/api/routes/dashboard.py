from fastapi import APIRouter, Depends
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.analysis import Analysis, Finding, Severity
from app.models.project import Project
from app.models.ticket import Ticket, TicketStatus
from app.models.user import User
from app.schemas.analysis import DashboardRead

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardRead)
def get_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardRead:
    is_admin = current_user.role.value == "admin"
    project_query = db.query(func.count(Project.id))
    analysis_query = db.query(func.count(Analysis.id))
    ticket_query = db.query(func.count(Ticket.id)).filter(
        Ticket.status.in_([TicketStatus.OPEN, TicketStatus.IN_PROGRESS])
    )
    finding_query = db.query(Finding.severity, func.count(Finding.id)).join(
        Analysis, Finding.analysis_id == Analysis.id
    )
    recent_query = db.query(Analysis).options(selectinload(Analysis.findings))
    if not is_admin:
        project_query = project_query.filter(Project.owner_id == current_user.id)
        analysis_query = analysis_query.filter(Analysis.owner_id == current_user.id)
        if current_user.role.value == "developer":
            ticket_query = ticket_query.filter(
                or_(Ticket.assigned_to_id == current_user.id, Ticket.created_by_id == current_user.id)
            )
        else:
            ticket_query = ticket_query.filter(Ticket.created_by_id == current_user.id)
        finding_query = finding_query.filter(Analysis.owner_id == current_user.id)
        recent_query = recent_query.filter(Analysis.owner_id == current_user.id)

    findings_by_severity = {severity.value: 0 for severity in Severity}
    for severity, count in finding_query.group_by(Finding.severity).all():
        findings_by_severity[severity.value] = count
    recent = recent_query.order_by(Analysis.created_at.desc()).limit(5).all()

    return DashboardRead(
        projects_count=project_query.scalar() or 0,
        analyses_count=analysis_query.scalar() or 0,
        open_tickets_count=ticket_query.scalar() or 0,
        findings_by_severity=findings_by_severity,
        recent_analyses=recent,
    )
