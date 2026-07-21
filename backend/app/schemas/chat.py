from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.models.chat import MessageRole, ModelCallPurpose, ModelCallStatus
from app.rag.retrieval import RetrievalMode


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: UUID | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("question must not be blank")
        return stripped


class CitationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_index: int
    document_chunk_id: UUID | None
    document_id: UUID
    document_version_id: UUID
    document_name: str
    content: str
    score: float
    vector_score: float | None
    keyword_score: float | None
    fusion_score: float | None
    rerank_score: float | None
    vector_rank: int | None
    keyword_rank: int | None
    start_char: int
    end_char: int
    page_start: int | None
    page_end: int | None
    heading_path: list[str] | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def source_label(self) -> str:
        return f"S{self.source_index}"


class ModelCallRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    model: str
    purpose: ModelCallPurpose
    status: ModelCallStatus
    input_tokens: int
    output_tokens: int
    total_tokens: int
    latency_ms: int
    estimated_cost: Decimal
    cost_currency: str
    provider_request_id: str | None
    created_at: datetime


class ChatResponse(BaseModel):
    conversation_id: UUID
    user_message_id: UUID
    assistant_message_id: UUID
    answer: str
    raw_model_answer: str | None = None
    citation_alignment_applied: bool = False
    retrieval_query: str
    refused: bool
    refusal_reason: str | None
    retrieval_mode: RetrievalMode
    rerank_provider: str | None
    rerank_model: str | None
    rerank_total_tokens: int
    rerank_latency_ms: int | None
    citations: list[CitationRead]
    query_rewrite_call: ModelCallRead | None
    model_call: ModelCallRead | None


class ChatStreamStatusData(BaseModel):
    phase: str
    conversation_id: UUID | None = None
    retrieval_query: str | None = None
    retrieved_count: int | None = None


class ChatStreamDeltaData(BaseModel):
    text: str


class ChatStreamAnswerResetData(BaseModel):
    answer: str
    reason: str | None


class ChatStreamErrorData(BaseModel):
    code: str
    message: str
    retryable: bool


class ConversationMessageRead(BaseModel):
    id: UUID
    turn_index: int
    role: MessageRole
    content: str
    raw_model_content: str | None
    citation_alignment_applied: bool
    retrieval_query: str | None
    refused: bool
    refusal_reason: str | None
    retrieval_mode: str | None
    rerank_model: str | None
    citations: list[CitationRead]
    model_call: ModelCallRead | None
    created_at: datetime


class ConversationMessagesResponse(BaseModel):
    conversation_id: UUID
    knowledge_base_id: UUID
    title: str | None
    messages: list[ConversationMessageRead]


class ConversationSummaryRead(BaseModel):
    id: UUID
    knowledge_base_id: UUID
    title: str | None
    message_count: int
    created_at: datetime
    updated_at: datetime
