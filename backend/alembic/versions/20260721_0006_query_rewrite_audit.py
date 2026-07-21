"""Audit retrieval queries and model call purposes.

Revision ID: 20260721_0006
Revises: 20260720_0005
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260721_0006"
down_revision: str | None = "20260720_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("retrieval_query", sa.Text(), nullable=True))
    op.add_column(
        "model_call_logs",
        sa.Column(
            "purpose",
            sa.String(length=30),
            server_default="ANSWER_GENERATION",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("model_call_logs", "purpose")
    op.drop_column("messages", "retrieval_query")
