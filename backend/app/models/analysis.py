import enum
import uuid

from sqlalchemy import JSON, Enum, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base_class import Base


class Severity(str, enum.Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class Analysis(Base):
    __tablename__ = "analyses"

    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    language: Mapped[str] = mapped_column(String(50), nullable=False)
    engine: Mapped[str] = mapped_column(String(100), nullable=False)
    finding_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reviewed_file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    skipped_file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    health_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    technologies: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    project_structure: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)

    findings = relationship("Finding", back_populates="analysis", cascade="all, delete-orphan")


class Finding(Base):
    __tablename__ = "findings"

    analysis_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_id: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[Severity] = mapped_column(
        Enum(Severity, values_callable=lambda enum_type: [item.value for item in enum_type]), nullable=False
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    code_snippet: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="static")
    file_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    analysis = relationship("Analysis", back_populates="findings")
