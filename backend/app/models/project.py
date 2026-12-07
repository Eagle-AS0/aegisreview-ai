import enum
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class ProjectStatus(str, enum.Enum):
    CREATED = "created"       # project record exists, nothing uploaded yet
    ANALYZING = "analyzing"   # analysis in progress
    ANALYZED = "analyzed"     # at least one completed analysis
    FAILED = "failed"         # last analysis attempt failed


class Project(Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str | None] = mapped_column(String(50), nullable=True)
    health_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    technology_stack: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[ProjectStatus] = mapped_column(Enum(ProjectStatus), default=ProjectStatus.CREATED, nullable=False)

    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=False)
    owner = relationship("User", back_populates="projects")
