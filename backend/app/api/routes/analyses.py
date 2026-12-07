import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session, selectinload
from urllib.parse import quote

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.analysis import Analysis, Finding, Severity
from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from app.schemas.analysis import AnalysisCreate, AnalysisRead
from app.services.ai_review import review_with_ai
from app.services.analyzer import detect_language, scan_source
from app.services.activity import record_activity
from app.services.project_analysis import HEALTH_SCORE_EXPLANATION

router = APIRouter(prefix="/analyses", tags=["analyses"])


def _owned_analysis(db: Session, analysis_id: uuid.UUID, current_user: User) -> Analysis:
    analysis = (
        db.query(Analysis)
        .options(selectinload(Analysis.findings))
        .filter(Analysis.id == analysis_id)
    )
    if current_user.role != UserRole.ADMIN:
        analysis = analysis.filter(Analysis.owner_id == current_user.id)
    analysis = (
        analysis
        .first()
    )
    if analysis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found")
    return analysis


@router.post("", response_model=AnalysisRead, status_code=status.HTTP_201_CREATED)
def create_analysis(
    payload: AnalysisCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Analysis:
    if len(payload.source_code.encode("utf-8")) > settings.MAX_ANALYSIS_BYTES:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Source code exceeds the size limit")
    try:
        language = detect_language(payload.file_name)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from error

    project = None
    if payload.project_id is not None:
        project = db.query(Project).filter(
            Project.id == payload.project_id, Project.owner_id == current_user.id
        ).first()
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if payload.use_ai and not payload.external_processing_consent:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Explicit consent is required before source code can be sent to the configured AI provider",
        )

    findings = scan_source(payload.source_code)
    engine = "AegisReview static rules"
    if payload.use_ai:
        try:
            findings.extend(review_with_ai(payload.source_code, language))
        except RuntimeError as error:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(error)) from error
        engine += " + configured AI provider"

    analysis = Analysis(
        owner_id=current_user.id,
        project_id=payload.project_id,
        file_name=payload.file_name.replace("\\", "/").rsplit("/", 1)[-1],
        language=language,
        engine=engine,
        finding_count=len(findings),
    )
    analysis.findings = [
        Finding(
            rule_id=item["rule_id"],
            title=item["title"],
            severity=Severity(item["severity"]),
            line_number=item["line_number"],
            description=item["description"],
            recommendation=item["recommendation"],
            code_snippet=item["code_snippet"],
            source=item["source"],
        )
        for item in findings
    ]
    db.add(analysis)
    if project is not None:
        project.status = ProjectStatus.ANALYZED
    db.flush()
    record_activity(
        db,
        current_user.id,
        "analysis.completed",
        "analysis",
        analysis.id,
        f"Completed source review for {analysis.file_name}: {analysis.finding_count} findings.",
    )
    db.commit()
    db.refresh(analysis)
    return _owned_analysis(db, analysis.id, current_user)


@router.get("", response_model=list[AnalysisRead])
def list_analyses(
    project_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Analysis]:
    query = (
        db.query(Analysis)
        .options(selectinload(Analysis.findings))
    )
    if current_user.role != UserRole.ADMIN:
        query = query.filter(Analysis.owner_id == current_user.id)
    if project_id is not None:
        query = query.filter(Analysis.project_id == project_id)
    return query.order_by(Analysis.created_at.desc()).all()


@router.get("/{analysis_id}", response_model=AnalysisRead)
def get_analysis(
    analysis_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Analysis:
    return _owned_analysis(db, analysis_id, current_user)


@router.get("/{analysis_id}/report.pdf")
def download_analysis_report(
    analysis_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    analysis = _owned_analysis(db, analysis_id, current_user)
    from io import BytesIO
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    output = BytesIO()
    document = SimpleDocTemplate(output, pagesize=letter, title="AegisReview security review report")
    styles = getSampleStyleSheet()
    elements = [
        Paragraph("AegisReview AI - Security Review Report", styles["Title"]),
        Spacer(1, 12),
        Paragraph(f"File: {escape(analysis.file_name)}", styles["BodyText"]),
        Paragraph(f"Language: {escape(analysis.language)}", styles["BodyText"]),
        Paragraph(f"Analysis engine: {escape(analysis.engine)}", styles["BodyText"]),
        Paragraph(f"Findings: {analysis.finding_count}", styles["BodyText"]),
        Spacer(1, 12),
    ]
    if analysis.health_score is not None:
        technologies = ", ".join(analysis.technologies or []) or "Not detected"
        elements.extend(
            [
                Paragraph(f"Project health score: {analysis.health_score}/100", styles["Heading2"]),
                Paragraph(escape(HEALTH_SCORE_EXPLANATION), styles["BodyText"]),
                Paragraph(f"Files reviewed: {analysis.reviewed_file_count}", styles["BodyText"]),
                Paragraph(
                    f"Files skipped (unsupported, binary, or over size limits): {analysis.skipped_file_count}",
                    styles["BodyText"],
                ),
                Paragraph(f"Technologies: {escape(technologies)}", styles["BodyText"]),
                Spacer(1, 12),
            ]
        )
    for finding in analysis.findings:
        elements.append(Paragraph(f"{escape(finding.title)} ({escape(finding.severity.value)})", styles["Heading3"]))
        location = f"File: {escape(finding.file_path)} | " if finding.file_path else ""
        elements.append(
            Paragraph(f"{location}Rule: {escape(finding.rule_id)} | Line: {finding.line_number}", styles["BodyText"])
        )
        elements.append(Paragraph(escape(finding.description), styles["BodyText"]))
        elements.append(Paragraph(f"Suggested fix: {escape(finding.recommendation)}", styles["BodyText"]))
        elements.append(Paragraph(f"Code: {escape(finding.code_snippet)}", styles["Code"]))
        elements.append(Spacer(1, 8))
    if not analysis.findings:
        elements.append(Paragraph("No findings were identified by the configured analysis engines.", styles["BodyText"]))
    document.build(elements)
    file_name = analysis.file_name.rsplit(".", 1)[0] + "-review.pdf"
    return Response(
        content=output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name)}"},
    )
