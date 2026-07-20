from uuid import UUID

from pydantic import BaseModel, Field


class VectorSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=50)


class VectorSearchHit(BaseModel):
    chunk_id: UUID
    document_id: UUID
    document_version_id: UUID
    document_name: str
    score: float
    content: str
    start_char: int
    end_char: int
    page_start: int | None
    page_end: int | None
    heading_path: list[str] | None


class VectorSearchResponse(BaseModel):
    query: str
    embedding_model: str
    results: list[VectorSearchHit]

