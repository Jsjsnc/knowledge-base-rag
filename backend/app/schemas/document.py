from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.document import DocumentStatus, DocumentVisibility, IngestionStatus


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    knowledge_base_id: UUID
    display_name: str
    status: DocumentStatus
    visibility: DocumentVisibility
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
    source_url: str | None
    source_fetched_at: datetime | None
    created_at: datetime


class IngestionJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_version_id: UUID
    status: IngestionStatus
    error_code: str | None
    error_message: str | None
    celery_task_id: str | None
    stage: str
    progress_percent: int
    attempt_count: int
    retryable: bool
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DocumentListItemRead(DocumentRead):
    latest_version: DocumentVersionRead | None
    ingestion_job: IngestionJobRead | None


class DocumentUploadResponse(BaseModel):
    document: DocumentRead
    version: DocumentVersionRead
    ingestion_job: IngestionJobRead


class WebPageIngestRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2048)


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
