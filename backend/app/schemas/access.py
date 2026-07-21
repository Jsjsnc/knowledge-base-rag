from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.access import KnowledgeBaseRole
from app.models.document import DocumentVisibility


class KnowledgeBaseMemberUpsert(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    role: KnowledgeBaseRole

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()


class KnowledgeBaseMemberRead(BaseModel):
    user_id: UUID
    username: str
    role: KnowledgeBaseRole
    created_at: datetime


class DocumentAccessUpdate(BaseModel):
    visibility: DocumentVisibility
    allowed_usernames: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("allowed_usernames")
    @classmethod
    def normalize_usernames(cls, value: list[str]) -> list[str]:
        normalized = [username.strip().lower() for username in value]
        if any(not username for username in normalized):
            raise ValueError("allowed_usernames cannot contain blank values")
        if len(set(normalized)) != len(normalized):
            raise ValueError("allowed_usernames cannot contain duplicates")
        return normalized


class DocumentAccessRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    visibility: DocumentVisibility
    allowed_users: list[KnowledgeBaseMemberRead]
