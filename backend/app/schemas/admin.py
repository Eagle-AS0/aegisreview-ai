import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models.project import ProjectStatus
from app.models.user import UserRole
from app.schemas.analysis import AnalysisRead


class UserUpdate(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None


class AdminProjectRead(BaseModel):
    id: uuid.UUID
    name: str
    owner_id: uuid.UUID
    owner_full_name: str
    owner_email: str
    status: ProjectStatus
    health_score: int | None
    technology_stack: list[str] | None
    last_reviewed_at: datetime | None
    created_at: datetime


class AdminAnalysisRead(AnalysisRead):
    owner_email: str
