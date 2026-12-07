import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.analysis import Analysis, Finding, Severity
from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from app.schemas.analysis import AnalysisRead
from app.schemas.project import ProjectCreate, ProjectRead, ProjectUpdate
from app.services.project_analysis import (
    ProjectArchiveError,
    calculate_health_score,
    inspect_project_archive,
)
from app.services.activity import record_activity

router = APIRouter(prefix="/projects", tags=["projects"])


def _get_owned_project_or_404(project_id: uuid.UUID, db: Session, current_user: User) -> Project:
    project = db.get(Project, project_id)
    if project is None or (project.owner_id != current_user.id and current_user.role != UserRole.ADMIN):
        # 404 rather than 403 on a mismatched owner, so we don't leak whether
        # the project id exists at all to someone who doesn't own it.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.get("", response_model=list[ProjectRead])
def list_projects(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> list[Project]:
    query = db.query(Project)
    if current_user.role != UserRole.ADMIN:
        query = query.filter(Project.owner_id == current_user.id)
    return query.order_by(Project.created_at.desc()).all()


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> Project:
    project = Project(**payload.model_dump(), owner_id=current_user.id)
    db.add(project)
    db.flush()
    record_activity(
        db,
        current_user.id,
        "project.created",
        "project",
        project.id,
        f"Created project: {project.name}",
    )
    db.commit()
    db.refresh(project)
    return project


@router.post("/{project_id}/reviews", response_model=AnalysisRead, status_code=status.HTTP_201_CREATED)
def review_project_archive(
    project_id: uuid.UUID,
    archive: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Analysis:
    project = _get_owned_project_or_404(project_id, db, current_user)
    project.status = ProjectStatus.ANALYZING
    db.commit()

    try:
        archive.file.seek(0)
        archive_bytes = archive.file.read(settings.MAX_PROJECT_ARCHIVE_BYTES + 1)
        if len(archive_bytes) > settings.MAX_PROJECT_ARCHIVE_BYTES:
            raise ProjectArchiveError("Project archive exceeds the 25 MB upload limit", 413)
        inspection = inspect_project_archive(archive_bytes)
    except ProjectArchiveError as error:
        project.status = ProjectStatus.FAILED
        db.commit()
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error

    score = calculate_health_score(inspection.findings)
    analysis = Analysis(
        owner_id=project.owner_id,
        project_id=project.id,
        file_name=f"{project.name}.zip",
        language="Project",
        engine="AegisReview project rules",
        finding_count=len(inspection.findings),
        reviewed_file_count=inspection.reviewed_file_count,
        skipped_file_count=inspection.skipped_file_count,
        health_score=score,
        technologies=inspection.technologies,
        project_structure=inspection.structure,
        findings=[
            Finding(
                rule_id=item["rule_id"],
                title=item["title"],
                severity=Severity(item["severity"]),
                line_number=item["line_number"],
                description=item["description"],
                recommendation=item["recommendation"],
                code_snippet=item["code_snippet"],
                source=item["source"],
                file_path=item["file_path"],
            )
            for item in inspection.findings
        ],
    )
    project.health_score = score
    project.technology_stack = inspection.technologies
    project.last_reviewed_at = datetime.now(timezone.utc)
    project.status = ProjectStatus.ANALYZED
    db.add(analysis)
    db.flush()
    record_activity(
        db,
        current_user.id,
        "project.reviewed",
        "analysis",
        analysis.id,
        f"Reviewed project {project.name}: score {score}/100, {len(inspection.findings)} findings.",
    )
    db.commit()
    db.refresh(analysis)
    return analysis


@router.get("/{project_id}", response_model=ProjectRead)
def get_project(
    project_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> Project:
    return _get_owned_project_or_404(project_id, db, current_user)


@router.patch("/{project_id}", response_model=ProjectRead)
def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Project:
    project = _get_owned_project_or_404(project_id, db, current_user)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: uuid.UUID, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
) -> None:
    project = _get_owned_project_or_404(project_id, db, current_user)
    db.delete(project)
    db.commit()
