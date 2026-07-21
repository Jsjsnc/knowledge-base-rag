"""Audit deterministic citation alignment.

Revision ID: 20260721_0007
Revises: 20260721_0006
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260721_0007"
down_revision: str | None = "20260721_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("raw_model_content", sa.Text(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column(
            "citation_alignment_applied",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("messages", "citation_alignment_applied")
    op.drop_column("messages", "raw_model_content")
