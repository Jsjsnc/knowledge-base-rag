from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.rag.retrieval import RetrievalMode


class VectorSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    mode: RetrievalMode | None = None

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be blank")
        return stripped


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
    vector_score: float | None
    keyword_score: float | None
    fusion_score: float | None
    rerank_score: float | None
    vector_rank: int | None
    keyword_rank: int | None


class VectorSearchResponse(BaseModel):
    query: str
    mode: RetrievalMode
    embedding_model: str | None
    vector_candidate_count: int
    keyword_candidate_count: int
    rerank_provider: str | None
    rerank_model: str | None
    rerank_total_tokens: int
    rerank_latency_ms: int | None
    rerank_request_id: str | None
    cache_hit: bool = False
    results: list[VectorSearchHit]
