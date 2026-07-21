"""Add webpage source audit fields.

Revision ID: 20260721_0008
Revises: 20260721_0007
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260721_0008"
down_revision: str | None = "20260721_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "document_versions",
        sa.Column("source_url", sa.String(length=2048), nullable=True),
    )
    op.add_column(
        "document_versions",
        sa.Column("source_fetched_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("document_versions", "source_fetched_at")
    op.drop_column("document_versions", "source_url")
