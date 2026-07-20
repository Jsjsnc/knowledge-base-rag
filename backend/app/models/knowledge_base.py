from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.schemas.knowledge_base import KnowledgeBaseCreate


class KnowledgeBase(TimestampMixin, Base):
    """A logical collection of documents that share one retrieval index."""

    __tablename__ = "knowledge_bases"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)

    @classmethod
    def from_create(cls, data: "KnowledgeBaseCreate") -> "KnowledgeBase":
        return cls(**data.model_dump())

