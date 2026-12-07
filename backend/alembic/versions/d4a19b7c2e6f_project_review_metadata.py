"""Store project health and file-aware project review metadata.

Revision ID: d4a19b7c2e6f
Revises: c18d4f6a90be
Create Date: 2026-12-07
"""

from alembic import op
import sqlalchemy as sa


revision = "d4a19b7c2e6f"
down_revision = "c18d4f6a90be"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("health_score", sa.Integer(), nullable=True))
    op.add_column("projects", sa.Column("technology_stack", sa.JSON(), nullable=True))
    op.add_column("projects", sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column(
        "analyses",
        sa.Column("reviewed_file_count", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column("analyses", sa.Column("health_score", sa.Integer(), nullable=True))
    op.add_column("analyses", sa.Column("technologies", sa.JSON(), nullable=True))
    op.add_column("analyses", sa.Column("project_structure", sa.JSON(), nullable=True))

    op.add_column("findings", sa.Column("file_path", sa.String(length=1024), nullable=True))


def downgrade() -> None:
    op.drop_column("findings", "file_path")
    op.drop_column("analyses", "project_structure")
    op.drop_column("analyses", "technologies")
    op.drop_column("analyses", "health_score")
    op.drop_column("analyses", "reviewed_file_count")
    op.drop_column("projects", "last_reviewed_at")
    op.drop_column("projects", "technology_stack")
    op.drop_column("projects", "health_score")
