"""Add keyword search data and explainable hybrid retrieval metadata."""

import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260720_0005"
down_revision: str | None = "20260720_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LATIN_OR_NUMBER_TOKEN = re.compile(r"[a-z0-9]+")
CJK_SEQUENCE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("retrieval_mode", sa.String(length=30), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("rerank_model", sa.String(length=200), nullable=True),
    )
    op.add_column(
        "message_citations",
        sa.Column("vector_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "message_citations",
        sa.Column("keyword_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "message_citations",
        sa.Column("fusion_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "message_citations",
        sa.Column("rerank_score", sa.Float(), nullable=True),
    )
    op.add_column(
        "message_citations",
        sa.Column("vector_rank", sa.Integer(), nullable=True),
    )
    op.add_column(
        "message_citations",
        sa.Column("keyword_rank", sa.Integer(), nullable=True),
    )
    op.add_column(
        "document_chunks",
        sa.Column("search_tokens", sa.Text(), nullable=True),
    )
    connection = op.get_bind()
    rows = connection.execute(
        sa.text("SELECT id, content FROM document_chunks")
    ).mappings()
    updates: list[dict[str, object]] = []
    for row in rows:
        updates.append(
            {
                "chunk_id": row["id"],
                "search_tokens": _build_search_tokens(str(row["content"])),
            }
        )
        if len(updates) == 500:
            _write_updates(connection, updates)
            updates.clear()
    if updates:
        _write_updates(connection, updates)

    op.alter_column("document_chunks", "search_tokens", nullable=False)
    op.create_index(
        "ix_document_chunks_search_vector_gin",
        "document_chunks",
        [sa.text("to_tsvector('simple', search_tokens)")],
        unique=False,
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_document_chunks_search_vector_gin",
        table_name="document_chunks",
    )
    op.drop_column("document_chunks", "search_tokens")
    op.drop_column("message_citations", "keyword_rank")
    op.drop_column("message_citations", "vector_rank")
    op.drop_column("message_citations", "rerank_score")
    op.drop_column("message_citations", "fusion_score")
    op.drop_column("message_citations", "keyword_score")
    op.drop_column("message_citations", "vector_score")
    op.drop_column("messages", "rerank_model")
    op.drop_column("messages", "retrieval_mode")


def _build_search_tokens(text: str) -> str:
    lowered = text.lower()
    tokens = LATIN_OR_NUMBER_TOKEN.findall(lowered)
    for sequence in CJK_SEQUENCE.findall(text):
        if len(sequence) > 1:
            tokens.extend(
                sequence[index : index + 2]
                for index in range(len(sequence) - 1)
            )
    return " ".join(tokens)


def _write_updates(
    connection: sa.Connection,
    updates: list[dict[str, object]],
) -> None:
    connection.execute(
        sa.text(
            "UPDATE document_chunks "
            "SET search_tokens = :search_tokens "
            "WHERE id = :chunk_id"
        ),
        updates,
    )
