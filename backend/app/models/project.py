import enum
import uuid

from sqlalchemy import Enum, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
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
    status: Mapped[ProjectStatus] = mapped_column(Enum(ProjectStatus), default=ProjectStatus.CREATED, nullable=False)

    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    owner = relationship("User", back_populates="projects")

    # health_score / findings_count are left off for now — they belong to the
    # Analysis model (next phase), not the Project itself, since a project can
    # have multiple analyses over time.
