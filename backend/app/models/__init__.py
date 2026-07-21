"""SQLAlchemy model registry used by Alembic."""

from app.models.access import (
    DocumentPermission,
    KnowledgeBaseMember,
    KnowledgeBaseRole,
    User,
)
from app.models.chat import (
    Conversation,
    Message,
    MessageCitation,
    MessageRole,
    ModelCallLog,
    ModelCallPurpose,
    ModelCallStatus,
)
from app.models.document import (
    Document,
    DocumentChunk,
    DocumentStatus,
    DocumentVersion,
    DocumentVisibility,
    IngestionJob,
    IngestionStatus,
)
from app.models.knowledge_base import KnowledgeBase

__all__ = [
    "Conversation",
    "DocumentPermission",
    "Document",
    "DocumentChunk",
    "DocumentStatus",
    "DocumentVisibility",
    "DocumentVersion",
    "IngestionJob",
    "IngestionStatus",
    "KnowledgeBase",
    "KnowledgeBaseMember",
    "KnowledgeBaseRole",
    "Message",
    "MessageCitation",
    "MessageRole",
    "ModelCallLog",
    "ModelCallPurpose",
    "ModelCallStatus",
    "User",
]
