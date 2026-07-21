"""Add users, memberships, document permissions, and conversation ownership.

Revision ID: 20260721_0010
Revises: 20260721_0009
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20260721_0010"
down_revision: str | None = "20260721_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "knowledge_base_members",
        sa.Column("knowledge_base_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("knowledge_base_id", "user_id"),
    )
    op.create_index(
        "ix_knowledge_base_members_user_id",
        "knowledge_base_members",
        ["user_id"],
    )
    op.create_index(
        "ix_knowledge_base_members_role",
        "knowledge_base_members",
        ["role"],
    )

    op.add_column(
        "documents",
        sa.Column(
            "visibility",
            sa.String(length=30),
            server_default="KNOWLEDGE_BASE",
            nullable=False,
        ),
    )
    op.create_index("ix_documents_visibility", "documents", ["visibility"])

    op.create_table(
        "document_permissions",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("document_id", "user_id"),
    )
    op.create_index(
        "ix_document_permissions_user_id",
        "document_permissions",
        ["user_id"],
    )

    op.add_column("conversations", sa.Column("user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_conversations_user_id_users",
        "conversations",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_conversations_user_id", table_name="conversations")
    op.drop_constraint("fk_conversations_user_id_users", "conversations", type_="foreignkey")
    op.drop_column("conversations", "user_id")
    op.drop_index("ix_document_permissions_user_id", table_name="document_permissions")
    op.drop_table("document_permissions")
    op.drop_index("ix_documents_visibility", table_name="documents")
    op.drop_column("documents", "visibility")
    op.drop_index("ix_knowledge_base_members_role", table_name="knowledge_base_members")
    op.drop_index("ix_knowledge_base_members_user_id", table_name="knowledge_base_members")
    op.drop_table("knowledge_base_members")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_table("users")
