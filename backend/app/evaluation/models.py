from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from app.rag.retrieval import RetrievalMode
from app.schemas.chat import ChatResponse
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
            raise ValueError("unanswerable questions cannot contain an answer or relevant sources")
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


class AnswerJudgeVerdict(BaseModel):
    correctness_score: float = Field(ge=0, le=1)
    faithfulness_score: float = Field(ge=0, le=1)
    correctness_reason: str = Field(min_length=1, max_length=1000)
    faithfulness_reason: str = Field(min_length=1, max_length=1000)


class JudgeCallResult(BaseModel):
    provider: str
    model: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    latency_ms: int = Field(ge=0)
    estimated_cost: Decimal = Field(ge=0)
    cost_currency: str
    provider_request_id: str | None = None
    verdict: AnswerJudgeVerdict


class AnswerQualityMetrics(BaseModel):
    refusal_correct: bool
    answer_correct: bool | None
    correctness_score: float | None = Field(default=None, ge=0, le=1)
    faithfulness_score: float | None = Field(default=None, ge=0, le=1)
    citation_precision: float = Field(ge=0, le=1)
    citation_recall: float = Field(ge=0, le=1)
    matched_citation_count: int = Field(ge=0)
    cited_source_count: int = Field(ge=0)
    matched_relevant_source_count: int = Field(ge=0)
    relevant_source_count: int = Field(ge=0)


class AnswerQuestionRunResult(BaseModel):
    question_id: str
    question: str
    expected_answer: str | None
    answerable: bool
    relevant_source_count: int = Field(ge=0)
    success: bool
    latency_ms: int = Field(ge=0)
    status_code: int | None = None
    error: str | None = None
    response: ChatResponse | None = None
    metrics: AnswerQualityMetrics | None = None
    judge_call: JudgeCallResult | None = None
    judge_error: str | None = None


class AnswerEvaluationSummary(BaseModel):
    official: bool
    pilot: bool
    dataset_question_count: int
    evaluated_question_count: int
    approved_question_count: int
    answerable_count: int
    unanswerable_count: int
    successful_count: int
    success_rate: float
    judge_attempted_count: int
    judge_success_count: int
    answer_correctness_rate: float
    average_correctness_score: float
    average_faithfulness_score: float
    citation_accuracy: float
    citation_recall: float
    refusal_accuracy: float
    unanswerable_refusal_rate: float
    average_latency_ms: float
    p95_latency_ms: int
    rerank_total_tokens: int
    answer_total_tokens: int
    answer_estimated_cost: Decimal
    judge_total_tokens: int
    judge_estimated_cost: Decimal
    cost_currency: str
