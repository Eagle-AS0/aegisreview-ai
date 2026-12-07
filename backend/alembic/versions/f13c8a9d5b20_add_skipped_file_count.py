"""Track files excluded from ZIP project reviews.

Revision ID: f13c8a9d5b20
Revises: e7b5c24d019a
"""

from alembic import op
import sqlalchemy as sa


revision = "f13c8a9d5b20"
down_revision = "e7b5c24d019a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "analyses",
        sa.Column("skipped_file_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("analyses", "skipped_file_count")
