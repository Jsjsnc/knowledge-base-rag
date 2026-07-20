from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.document import DocumentStatus, IngestionStatus


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    knowledge_base_id: UUID
    display_name: str
    status: DocumentStatus
    created_at: datetime
    updated_at: datetime


class DocumentVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    version_number: int
    original_filename: str
    content_type: str
    file_extension: str
    size_bytes: int
    sha256: str
    parser_name: str | None
    page_count: int | None
    character_count: int | None
    created_at: datetime


class IngestionJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_version_id: UUID
    status: IngestionStatus
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DocumentUploadResponse(BaseModel):
    document: DocumentRead
    version: DocumentVersionRead
    ingestion_job: IngestionJobRead


class DocumentDetailResponse(BaseModel):
    document: DocumentRead
    versions: list[DocumentVersionRead]


class DocumentContentResponse(BaseModel):
    version_id: UUID
    document_id: UUID
    text: str
    parser_name: str
    page_count: int | None
    character_count: int
