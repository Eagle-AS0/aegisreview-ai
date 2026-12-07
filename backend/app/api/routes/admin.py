import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_admin
from app.db.session import get_db
from app.models.activity_log import ActivityLog
from app.models.analysis import Analysis
from app.models.project import Project
from app.models.user import User
from app.schemas.admin import AdminAnalysisRead, AdminProjectRead, UserUpdate
from app.schemas.analysis import AnalysisRead
from app.schemas.notification import ActivityRead
from app.schemas.user import UserRead
from app.services.activity import record_activity

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserRead])
def list_users(db: Session = Depends(get_db), _admin: User = Depends(require_admin)) -> list[User]:
    return db.query(User).order_by(User.created_at.desc()).all()


@router.get("/projects", response_model=list[AdminProjectRead])
def list_projects(db: Session = Depends(get_db), _admin: User = Depends(require_admin)) -> list[AdminProjectRead]:
    rows = (
        db.query(Project, User.full_name, User.email)
        .join(User, Project.owner_id == User.id)
        .order_by(Project.created_at.desc())
        .all()
    )
    return [
        AdminProjectRead(
            id=project.id,
            name=project.name,
            owner_id=project.owner_id,
            owner_full_name=owner_name,
            owner_email=owner_email,
            status=project.status,
            health_score=project.health_score,
            technology_stack=project.technology_stack,
            last_reviewed_at=project.last_reviewed_at,
            created_at=project.created_at,
        )
        for project, owner_name, owner_email in rows
    ]


@router.get("/analyses", response_model=list[AdminAnalysisRead])
def list_analyses(db: Session = Depends(get_db), _admin: User = Depends(require_admin)) -> list[AdminAnalysisRead]:
    rows = (
        db.query(Analysis, User.email)
        .options(selectinload(Analysis.findings))
        .join(User, Analysis.owner_id == User.id)
        .order_by(Analysis.created_at.desc())
        .all()
    )
    results = []
    for analysis, owner_email in rows:
        analysis_data = AnalysisRead.model_validate(analysis).model_dump()
        results.append(AdminAnalysisRead.model_validate({**analysis_data, "owner_email": owner_email}))
    return results


@router.get("/activity", response_model=list[ActivityRead])
def list_activity(db: Session = Depends(get_db), _admin: User = Depends(require_admin)) -> list[ActivityLog]:
    return db.query(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(100).all()


@router.patch("/users/{user_id}", response_model=UserRead)
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    current_admin: User = Depends(require_admin),
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    if user.id == current_admin.id and (changes.get("is_active") is False or "role" in changes):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot disable or change your own role")
    for field, value in changes.items():
        setattr(user, field, value)
    if changes:
        record_activity(
            db,
            current_admin.id,
            "user.updated",
            "user",
            user.id,
            f"Updated access for account {user.email}: {', '.join(sorted(changes))}.",
        )
    db.commit()
    db.refresh(user)
    return user
