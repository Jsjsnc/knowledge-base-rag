from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from app.rag.retrieval import RetrievalMode


class EvaluationDatasetRead(BaseModel):
    name: str
    document_count: int = Field(ge=1)
    question_count: int = Field(ge=1)
    approved_question_count: int = Field(ge=0)
    answerable_question_count: int = Field(ge=0)
    unanswerable_question_count: int = Field(ge=0)
    multi_evidence_question_count: int = Field(ge=0)
    dataset_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ExperimentConfigurationRead(BaseModel):
    chunk_size: int = Field(ge=1)
    chunk_overlap: int = Field(ge=0)
    embedding_provider: str
    embedding_model: str
    embedding_dimension: int = Field(ge=1)
    rerank_provider: str
    rerank_model: str
    retrieval_candidate_k: int = Field(ge=1)
    retrieval_rrf_k: int = Field(ge=1)


class RetrievalMetricsRead(BaseModel):
    mode: RetrievalMode
    question_count: int = Field(ge=1)
    successful_count: int = Field(ge=0)
    success_rate: float = Field(ge=0, le=1)
    hit_at_1: float = Field(ge=0, le=1)
    hit_at_3: float = Field(ge=0, le=1)
    recall_at_1: float = Field(ge=0, le=1)
    recall_at_3: float = Field(ge=0, le=1)
    mrr: float = Field(ge=0, le=1)
    average_latency_ms: float = Field(ge=0)
    p95_latency_ms: int = Field(ge=0)
    rerank_total_tokens: int = Field(ge=0)


class RetrievalEvaluationRunRead(BaseModel):
    run_id: str
    created_at: datetime
    official: bool
    configuration: ExperimentConfigurationRead
    modes: list[RetrievalMetricsRead]


class ChunkEvaluationRunRead(BaseModel):
    run_id: str
    created_at: datetime
    official: bool
    chunk_size: int = Field(ge=1)
    chunk_overlap: int = Field(ge=0)
    total_chunks: int = Field(ge=1)
    selected: bool
    metrics: RetrievalMetricsRead


class AnswerQualityRunRead(BaseModel):
    run_id: str
    created_at: datetime
    official: bool
    pilot: bool
    human_reviewed: bool
    dataset_question_count: int = Field(ge=1)
    evaluated_question_count: int = Field(ge=1)
    answerable_count: int = Field(ge=0)
    unanswerable_count: int = Field(ge=0)
    success_rate: float = Field(ge=0, le=1)
    answer_correctness_rate: float = Field(ge=0, le=1)
    average_faithfulness_score: float = Field(ge=0, le=1)
    citation_accuracy: float = Field(ge=0, le=1)
    citation_recall: float = Field(ge=0, le=1)
    refusal_accuracy: float = Field(ge=0, le=1)
    unanswerable_refusal_rate: float = Field(ge=0, le=1)
    average_latency_ms: float = Field(ge=0)
    p95_latency_ms: int = Field(ge=0)
    answer_total_tokens: int = Field(ge=0)
    judge_total_tokens: int = Field(ge=0)
    answer_estimated_cost: Decimal = Field(ge=0)
    judge_estimated_cost: Decimal = Field(ge=0)
    cost_currency: str
    cost_estimate_available: bool
    llm_model: str
    judge_model: str


class EvaluationDecisionRead(BaseModel):
    title: str
    summary: str
    tone: Literal["positive", "warning", "neutral"]


class EvaluationOverviewRead(BaseModel):
    manifest_version: int = Field(ge=1)
    dataset: EvaluationDatasetRead
    retrieval: RetrievalEvaluationRunRead
    chunk_ablation: list[ChunkEvaluationRunRead]
    answer_quality: AnswerQualityRunRead
    decisions: list[EvaluationDecisionRead]
