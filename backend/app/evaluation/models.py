from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from app.rag.retrieval import RetrievalMode
from app.schemas.retrieval import VectorSearchHit


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"


class RelevantSource(BaseModel):
    document_name: str = Field(min_length=1, max_length=255)
    evidence: str = Field(min_length=1, max_length=1000)


class EvaluationQuestion(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{2,99}$")
    question: str = Field(min_length=1, max_length=2000)
    answerable: bool
    expected_answer: str | None = Field(default=None, max_length=4000)
    relevant_sources: list[RelevantSource]
    tags: list[str] = Field(default_factory=list)
    review_status: ReviewStatus = ReviewStatus.PENDING

    @model_validator(mode="after")
    def validate_ground_truth(self) -> "EvaluationQuestion":
        if self.answerable:
            if not self.expected_answer or not self.expected_answer.strip():
                raise ValueError("answerable questions require an expected answer")
            if not self.relevant_sources:
                raise ValueError("answerable questions require at least one source")
        elif self.expected_answer is not None or self.relevant_sources:
            raise ValueError(
                "unanswerable questions cannot contain an answer or relevant sources"
            )
        return self


class QuestionMetrics(BaseModel):
    hit_at_k: dict[str, bool]
    recall_at_k: dict[str, float]
    reciprocal_rank: float
    first_relevant_rank: int | None


class RetrievedHit(BaseModel):
    result: VectorSearchHit
    matched_source_indices: list[int]


class QuestionRunResult(BaseModel):
    question_id: str
    question: str
    answerable: bool
    mode: RetrievalMode
    success: bool
    latency_ms: int
    status_code: int | None = None
    error: str | None = None
    metrics: QuestionMetrics | None = None
    retrieved: list[RetrievedHit] = Field(default_factory=list)
    embedding_model: str | None = None
    vector_candidate_count: int = 0
    keyword_candidate_count: int = 0
    rerank_provider: str | None = None
    rerank_model: str | None = None
    rerank_total_tokens: int = 0
    rerank_latency_ms: int | None = None
    rerank_request_id: str | None = None


class ModeSummary(BaseModel):
    mode: RetrievalMode
    question_count: int
    answerable_count: int
    successful_count: int
    success_rate: float
    hit_at_k: dict[str, float]
    recall_at_k: dict[str, float]
    mrr: float
    average_latency_ms: float
    p95_latency_ms: int
    rerank_total_tokens: int


class EvaluationSummary(BaseModel):
    official: bool
    dataset_question_count: int
    approved_question_count: int
    answerable_question_count: int
    modes: dict[str, ModeSummary]


class CorpusDocumentSummary(BaseModel):
    document_name: str
    character_count: int
    chunks: dict[str, int]


class CorpusVariantSummary(BaseModel):
    chunk_size: int
    chunk_overlap: int
    total_chunks: int
    minimum_chunks_per_document: int
    maximum_chunks_per_document: int
    average_chunks_per_document: float


class CorpusInspection(BaseModel):
    documents: list[CorpusDocumentSummary]
    variants: dict[str, CorpusVariantSummary]
