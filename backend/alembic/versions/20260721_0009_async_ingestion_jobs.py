"""Add asynchronous ingestion task metadata.

Revision ID: 20260721_0009
Revises: 20260721_0008
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260721_0009"
down_revision: str | None = "20260721_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ingestion_jobs",
        sa.Column("celery_task_id", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("stage", sa.String(length=50), server_default="QUEUED", nullable=False),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("progress_percent", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("retryable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("ingestion_jobs", "retryable")
    op.drop_column("ingestion_jobs", "attempt_count")
    op.drop_column("ingestion_jobs", "progress_percent")
    op.drop_column("ingestion_jobs", "stage")
    op.drop_column("ingestion_jobs", "celery_task_id")
