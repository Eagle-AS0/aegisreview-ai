import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.analysis import Severity


class AnalysisCreate(BaseModel):
    source_code: str = Field(min_length=1, max_length=200_000)
    file_name: str = Field(min_length=1, max_length=255)
    project_id: uuid.UUID | None = None
    use_ai: bool = False
    external_processing_consent: bool = False


class FindingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_id: str
    title: str
    severity: Severity
    line_number: int
    description: str
    recommendation: str
    code_snippet: str
    source: str
    file_path: str | None


class AnalysisRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID | None
    file_name: str
    language: str
    engine: str
    finding_count: int
    reviewed_file_count: int
    skipped_file_count: int
    health_score: int | None
    technologies: list[str] | None
    project_structure: list[str] | None
    created_at: datetime
    findings: list[FindingRead]


class DashboardRead(BaseModel):
    projects_count: int
    analyses_count: int
    open_tickets_count: int
    findings_by_severity: dict[str, int]
    recent_analyses: list[AnalysisRead]
