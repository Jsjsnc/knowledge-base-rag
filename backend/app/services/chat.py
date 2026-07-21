from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from time import perf_counter
from typing import cast
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.chat import (
    Conversation,
    Message,
    MessageCitation,
    MessageRole,
    ModelCallLog,
    ModelCallPurpose,
    ModelCallStatus,
)
from app.models.knowledge_base import KnowledgeBase
from app.rag.answering import (
    REFUSAL_ANSWER,
    ContextSource,
    HistoryMessage,
    align_single_citation_by_support,
    assemble_context,
    build_answer_messages,
    build_query_rewrite_messages,
    validate_answer_citations,
)
from app.rag.embeddings import EmbeddingProvider
from app.rag.exceptions import (
    ConversationNotFoundError,
    ConversationScopeError,
    KnowledgeBaseIndexMismatchError,
    LLMProviderError,
)
from app.rag.llms import LLMChatMessage, LLMCompletion, LLMProvider
from app.rag.rerankers import RerankProvider
from app.rag.retrieval import RetrievalMode
from app.services.retrieval import (
    RetrievalPipelineResult,
    is_result_relevant,
    retrieve,
)


@dataclass(frozen=True, slots=True)
class AnswerResult:
    conversation: Conversation
    user_message: Message
    assistant_message: Message
    citations: tuple[MessageCitation, ...]
    model_call: ModelCallLog | None
    query_rewrite_call: ModelCallLog | None
    retrieval_query: str
    retrieval: RetrievalPipelineResult


@dataclass(frozen=True, slots=True)
class ConversationMessageResult:
    message: Message
    citations: tuple[MessageCitation, ...]
    model_call: ModelCallLog | None


@dataclass(frozen=True, slots=True)
class ConversationSummaryResult:
    conversation: Conversation
    message_count: int


@dataclass(frozen=True, slots=True)
class AnswerStreamEvent:
    event: str
    data: object


@dataclass(frozen=True, slots=True)
class _PreparedGeneration:
    conversation: Conversation
    user_message: Message
    turn_index: int
    retrieval_query: str
    query_rewrite_call: ModelCallLog | None
    retrieval: RetrievalPipelineResult
    context: tuple[ContextSource, ...]
    messages: list[LLMChatMessage]


async def answer_question(
    session: AsyncSession,
    *,
    knowledge_base: KnowledgeBase,
    question: str,
    conversation_id: UUID | None,
    top_k: int,
    embedding_provider: EmbeddingProvider | None,
    rerank_provider: RerankProvider | None,
    llm_provider: LLMProvider,
    settings: Settings,
    user_id: UUID | None = None,
    document_ids: frozenset[UUID] | None = None,
) -> AnswerResult:
    prepared = await _prepare_generation(
        session,
        knowledge_base=knowledge_base,
        question=question,
        conversation_id=conversation_id,
        top_k=top_k,
        embedding_provider=embedding_provider,
        rerank_provider=rerank_provider,
        llm_provider=llm_provider,
        settings=settings,
        user_id=user_id,
        document_ids=document_ids,
    )
    if isinstance(prepared, AnswerResult):
        return prepared

    started_at = perf_counter()
    try:
        completion = await llm_provider.complete(prepared.messages)
    except LLMProviderError as error:
        await _audit_generation_failure(
            session,
            prepared=prepared,
            provider=llm_provider,
            error=error,
            latency_ms=_elapsed_ms(started_at),
            settings=settings,
        )
        raise

    return await _persist_generated_answer(
        session,
        prepared=prepared,
        provider=llm_provider,
        completion=completion,
        latency_ms=_elapsed_ms(started_at),
        settings=settings,
    )


async def stream_answer_question(
    session: AsyncSession,
    *,
    knowledge_base: KnowledgeBase,
    question: str,
    conversation_id: UUID | None,
    top_k: int,
    embedding_provider: EmbeddingProvider | None,
    rerank_provider: RerankProvider | None,
    llm_provider: LLMProvider,
    settings: Settings,
    user_id: UUID | None = None,
    document_ids: frozenset[UUID] | None = None,
) -> AsyncIterator[AnswerStreamEvent]:
    """Run the RAG pipeline and expose generation as domain-level stream events."""

    yield AnswerStreamEvent("status", {"phase": "preparing"})
    prepared = await _prepare_generation(
        session,
        knowledge_base=knowledge_base,
        question=question,
        conversation_id=conversation_id,
        top_k=top_k,
        embedding_provider=embedding_provider,
        rerank_provider=rerank_provider,
        llm_provider=llm_provider,
        settings=settings,
        user_id=user_id,
        document_ids=document_ids,
    )
    if isinstance(prepared, AnswerResult):
        yield AnswerStreamEvent("delta", {"text": prepared.assistant_message.content})
        yield AnswerStreamEvent("done", prepared)
        return

    yield AnswerStreamEvent(
        "status",
        {
            "phase": "generating",
            "conversation_id": prepared.conversation.id,
            "retrieval_query": prepared.retrieval_query,
            "retrieved_count": len(prepared.context),
        },
    )
    started_at = perf_counter()
    completion: LLMCompletion | None = None
    try:
        async for chunk in llm_provider.stream(prepared.messages):
            if chunk.delta:
                yield AnswerStreamEvent("delta", {"text": chunk.delta})
            if chunk.completion is not None:
                completion = chunk.completion
        if completion is None:
            raise LLMProviderError("LLM stream ended without completion metadata")
    except LLMProviderError as error:
        await _audit_generation_failure(
            session,
            prepared=prepared,
            provider=llm_provider,
            error=error,
            latency_ms=_elapsed_ms(started_at),
            settings=settings,
        )
        raise

    result = await _persist_generated_answer(
        session,
        prepared=prepared,
        provider=llm_provider,
        completion=completion,
        latency_ms=_elapsed_ms(started_at),
        settings=settings,
    )
    if result.assistant_message.content != completion.content:
        yield AnswerStreamEvent(
            "answer_reset",
            {
                "answer": result.assistant_message.content,
                "reason": (
                    "CITATION_ALIGNMENT"
                    if result.assistant_message.citation_alignment_applied
                    else result.assistant_message.refusal_reason
                ),
            },
        )
    for citation in result.citations:
        yield AnswerStreamEvent("citation", citation)
    yield AnswerStreamEvent("done", result)


async def _prepare_generation(
    session: AsyncSession,
    *,
    knowledge_base: KnowledgeBase,
    question: str,
    conversation_id: UUID | None,
    top_k: int,
    embedding_provider: EmbeddingProvider | None,
    rerank_provider: RerankProvider | None,
    llm_provider: LLMProvider,
    settings: Settings,
    user_id: UUID | None,
    document_ids: frozenset[UUID] | None,
) -> AnswerResult | _PreparedGeneration:
    mode = RetrievalMode(settings.retrieval_mode)
    if mode.uses_vector:
        if embedding_provider is None:
            raise ValueError("Configured retrieval mode requires an embedding provider")
        if knowledge_base.embedding_model not in {None, embedding_provider.model_name}:
            raise KnowledgeBaseIndexMismatchError(
                "Knowledge base must be reindexed with the configured embedding model"
            )

    conversation = await _get_or_create_conversation(
        session,
        knowledge_base_id=knowledge_base.id,
        conversation_id=conversation_id,
        first_question=question,
        user_id=user_id,
    )
    history = await _load_history(
        session,
        conversation_id=conversation.id,
        limit=settings.rag_history_message_limit,
    )
    turn_index = await _next_turn_index(session, conversation_id=conversation.id)
    user_message = Message(
        conversation_id=conversation.id,
        role=MessageRole.USER,
        turn_index=turn_index,
        content=question,
        retrieval_query=question,
    )
    conversation.updated_at = datetime.now(UTC)
    session.add(user_message)
    await session.commit()
    await session.refresh(user_message)

    retrieval_query, query_rewrite_call = await _rewrite_query(
        session,
        conversation=conversation,
        user_message=user_message,
        question=question,
        history=history,
        provider=llm_provider,
        settings=settings,
    )

    query_embedding = (
        await embedding_provider.embed_query(retrieval_query)
        if embedding_provider is not None and mode.uses_vector
        else None
    )
    retrieval = await retrieve(
        session,
        knowledge_base_id=knowledge_base.id,
        query=retrieval_query,
        mode=mode,
        query_embedding=query_embedding,
        embedding_model=(embedding_provider.model_name if embedding_provider is not None else None),
        top_k=top_k,
        candidate_k=settings.retrieval_candidate_k,
        rrf_k=settings.retrieval_rrf_k,
        rerank_provider=rerank_provider,
        document_ids=document_ids,
    )
    relevant_results = [
        result
        for result in retrieval.results
        if is_result_relevant(
            result,
            min_vector_score=settings.rag_min_relevance_score,
            min_keyword_score=settings.rag_min_keyword_score,
            min_rerank_score=settings.rag_min_rerank_score,
        )
    ]
    if not relevant_results:
        return await _persist_refusal(
            session,
            conversation=conversation,
            user_message=user_message,
            turn_index=turn_index,
            retrieval=retrieval,
            reason="INSUFFICIENT_RETRIEVAL_SCORE",
            query_rewrite_call=query_rewrite_call,
        )

    context = assemble_context(
        relevant_results,
        max_chars=settings.rag_context_max_chars,
    )
    if not context.sources:
        return await _persist_refusal(
            session,
            conversation=conversation,
            user_message=user_message,
            turn_index=turn_index,
            retrieval=retrieval,
            reason="EMPTY_CONTEXT",
            query_rewrite_call=query_rewrite_call,
        )

    messages = build_answer_messages(
        question=question,
        context=context,
        history=history,
    )
    return _PreparedGeneration(
        conversation=conversation,
        user_message=user_message,
        turn_index=turn_index,
        retrieval_query=retrieval_query,
        query_rewrite_call=query_rewrite_call,
        retrieval=retrieval,
        context=context.sources,
        messages=messages,
    )


async def _persist_generated_answer(
    session: AsyncSession,
    *,
    prepared: _PreparedGeneration,
    provider: LLMProvider,
    completion: LLMCompletion,
    latency_ms: int,
    settings: Settings,
) -> AnswerResult:
    alignment = align_single_citation_by_support(
        completion.content,
        sources=prepared.context,
    )
    validation = validate_answer_citations(
        alignment.answer,
        available_source_indices={source.source_index for source in prepared.context},
    )
    if not validation.is_valid:
        reason = (
            "MODEL_INSUFFICIENT_EVIDENCE"
            if validation.model_reported_insufficient_evidence
            else "INVALID_MODEL_CITATIONS"
        )
        answer = REFUSAL_ANSWER
        is_refusal = True
        cited_sources: tuple[ContextSource, ...] = ()
    else:
        reason = None
        answer = alignment.answer
        is_refusal = False
        sources_by_index = {source.source_index: source for source in prepared.context}
        cited_sources = tuple(sources_by_index[index] for index in validation.cited_indices)

    assistant_message = Message(
        conversation_id=prepared.conversation.id,
        role=MessageRole.ASSISTANT,
        turn_index=prepared.turn_index,
        content=answer,
        raw_model_content=(completion.content if answer != completion.content else None),
        citation_alignment_applied=alignment.applied,
        is_refusal=is_refusal,
        refusal_reason=reason,
        retrieval_mode=prepared.retrieval.mode.value,
        rerank_model=prepared.retrieval.rerank_model,
    )
    prepared.conversation.updated_at = datetime.now(UTC)
    session.add(assistant_message)
    await session.flush()

    citations = tuple(
        _citation_from_source(message_id=assistant_message.id, source=source)
        for source in cited_sources
    )
    session.add_all(citations)
    model_call = _successful_model_call(
        conversation_id=prepared.conversation.id,
        message_id=assistant_message.id,
        provider=provider,
        completion=completion,
        latency_ms=latency_ms,
        settings=settings,
        purpose=ModelCallPurpose.ANSWER_GENERATION,
    )
    session.add(model_call)
    await session.commit()
    await session.refresh(assistant_message)
    await session.refresh(model_call)
    return AnswerResult(
        conversation=prepared.conversation,
        user_message=prepared.user_message,
        assistant_message=assistant_message,
        citations=citations,
        model_call=model_call,
        query_rewrite_call=prepared.query_rewrite_call,
        retrieval_query=prepared.retrieval_query,
        retrieval=prepared.retrieval,
    )


async def get_conversation(
    session: AsyncSession,
    conversation_id: UUID,
    *,
    user_id: UUID | None = None,
) -> Conversation | None:
    return cast(
        Conversation | None,
        await session.scalar(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id,
            )
        ),
    )


async def list_conversations(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    user_id: UUID,
    limit: int = 100,
) -> list[ConversationSummaryResult]:
    rows = await session.execute(
        select(Conversation, func.count(Message.id))
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .where(
            Conversation.knowledge_base_id == knowledge_base_id,
            Conversation.user_id == user_id,
        )
        .group_by(Conversation.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(limit)
    )
    return [
        ConversationSummaryResult(conversation=conversation, message_count=int(message_count))
        for conversation, message_count in rows.all()
    ]


async def delete_conversation(
    session: AsyncSession,
    conversation: Conversation,
) -> None:
    await session.delete(conversation)
    await session.commit()


async def list_conversation_messages(
    session: AsyncSession,
    *,
    conversation_id: UUID,
) -> list[ConversationMessageResult]:
    role_order = case((Message.role == MessageRole.USER, 0), else_=1)
    message_rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.turn_index, role_order)
    )
    messages = list(message_rows.all())
    if not messages:
        return []

    message_ids = [message.id for message in messages]
    citation_rows = await session.scalars(
        select(MessageCitation)
        .where(MessageCitation.message_id.in_(message_ids))
        .order_by(MessageCitation.source_index)
    )
    citations_by_message: dict[UUID, list[MessageCitation]] = {}
    for citation in citation_rows.all():
        citations_by_message.setdefault(citation.message_id, []).append(citation)

    call_rows = await session.scalars(
        select(ModelCallLog)
        .where(ModelCallLog.message_id.in_(message_ids))
        .order_by(ModelCallLog.created_at)
    )
    calls_by_message = {
        call.message_id: call for call in call_rows.all() if call.message_id is not None
    }
    return [
        ConversationMessageResult(
            message=message,
            citations=tuple(citations_by_message.get(message.id, [])),
            model_call=calls_by_message.get(message.id),
        )
        for message in messages
    ]


async def _get_or_create_conversation(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    conversation_id: UUID | None,
    first_question: str,
    user_id: UUID | None,
) -> Conversation:
    if conversation_id is None:
        conversation = Conversation(
            knowledge_base_id=knowledge_base_id,
            user_id=user_id,
            title=first_question.strip()[:200],
        )
        session.add(conversation)
        await session.commit()
        await session.refresh(conversation)
        return conversation

    existing_conversation = await session.scalar(
        select(Conversation).where(Conversation.id == conversation_id).with_for_update()
    )
    if existing_conversation is None:
        raise ConversationNotFoundError("Conversation not found")
    if existing_conversation.user_id != user_id:
        raise ConversationNotFoundError("Conversation not found")
    if existing_conversation.knowledge_base_id != knowledge_base_id:
        raise ConversationScopeError("Conversation does not belong to the requested knowledge base")
    return existing_conversation


async def _load_history(
    session: AsyncSession,
    *,
    conversation_id: UUID,
    limit: int,
) -> list[HistoryMessage]:
    if limit <= 0:
        return []
    role_order = case((Message.role == MessageRole.USER, 0), else_=1)
    rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.turn_index.desc(), role_order.desc())
        .limit(limit)
    )
    messages = list(reversed(rows.all()))
    return [
        HistoryMessage(
            role="user" if message.role == MessageRole.USER else "assistant",
            content=message.content,
        )
        for message in messages
    ]


async def _rewrite_query(
    session: AsyncSession,
    *,
    conversation: Conversation,
    user_message: Message,
    question: str,
    history: list[HistoryMessage],
    provider: LLMProvider,
    settings: Settings,
) -> tuple[str, ModelCallLog | None]:
    if not settings.rag_query_rewrite_enabled or not history:
        return question, None

    started_at = perf_counter()
    try:
        completion = await provider.complete(
            build_query_rewrite_messages(question=question, history=history)
        )
    except LLMProviderError as error:
        model_call = _failed_model_call(
            conversation_id=conversation.id,
            message_id=user_message.id,
            provider=provider,
            purpose=ModelCallPurpose.QUERY_REWRITE,
            latency_ms=_elapsed_ms(started_at),
            settings=settings,
            error_code=error.code,
            error_message=str(error),
        )
        session.add(model_call)
        await session.commit()
        await session.refresh(model_call)
        return question, model_call

    retrieval_query = completion.content.strip()
    if len(retrieval_query) > settings.rag_query_rewrite_max_chars:
        model_call = _failed_model_call(
            conversation_id=conversation.id,
            message_id=user_message.id,
            provider=provider,
            purpose=ModelCallPurpose.QUERY_REWRITE,
            latency_ms=_elapsed_ms(started_at),
            settings=settings,
            error_code="INVALID_QUERY_REWRITE",
            error_message="Rewritten query exceeded the configured length limit",
            completion=completion,
        )
        session.add(model_call)
        await session.commit()
        await session.refresh(model_call)
        return question, model_call

    user_message.retrieval_query = retrieval_query
    model_call = _successful_model_call(
        conversation_id=conversation.id,
        message_id=user_message.id,
        provider=provider,
        completion=completion,
        latency_ms=_elapsed_ms(started_at),
        settings=settings,
        purpose=ModelCallPurpose.QUERY_REWRITE,
    )
    session.add(model_call)
    await session.commit()
    await session.refresh(user_message)
    await session.refresh(model_call)
    return retrieval_query, model_call


async def _audit_generation_failure(
    session: AsyncSession,
    *,
    prepared: _PreparedGeneration,
    provider: LLMProvider,
    error: LLMProviderError,
    latency_ms: int,
    settings: Settings,
) -> None:
    session.add(
        _failed_model_call(
            conversation_id=prepared.conversation.id,
            message_id=None,
            provider=provider,
            purpose=ModelCallPurpose.ANSWER_GENERATION,
            latency_ms=latency_ms,
            settings=settings,
            error_code=error.code,
            error_message=str(error),
        )
    )
    await session.commit()


async def _persist_refusal(
    session: AsyncSession,
    *,
    conversation: Conversation,
    user_message: Message,
    turn_index: int,
    retrieval: RetrievalPipelineResult,
    reason: str,
    query_rewrite_call: ModelCallLog | None,
) -> AnswerResult:
    assistant_message = Message(
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        turn_index=turn_index,
        content=REFUSAL_ANSWER,
        is_refusal=True,
        refusal_reason=reason,
        retrieval_mode=retrieval.mode.value,
        rerank_model=retrieval.rerank_model,
    )
    conversation.updated_at = datetime.now(UTC)
    session.add(assistant_message)
    await session.commit()
    await session.refresh(assistant_message)
    return AnswerResult(
        conversation=conversation,
        user_message=user_message,
        assistant_message=assistant_message,
        citations=(),
        model_call=None,
        query_rewrite_call=query_rewrite_call,
        retrieval_query=user_message.retrieval_query or user_message.content,
        retrieval=retrieval,
    )


async def _next_turn_index(
    session: AsyncSession,
    *,
    conversation_id: UUID,
) -> int:
    value = await session.scalar(
        select(func.coalesce(func.max(Message.turn_index), 0) + 1).where(
            Message.conversation_id == conversation_id
        )
    )
    return int(value or 1)


def _citation_from_source(
    *,
    message_id: UUID,
    source: ContextSource,
) -> MessageCitation:
    result = source.result
    return MessageCitation(
        message_id=message_id,
        document_chunk_id=result.chunk_id,
        source_index=source.source_index,
        document_id=result.document_id,
        document_version_id=result.document_version_id,
        document_name=result.document_name,
        content=source.content,
        score=result.score,
        vector_score=result.vector_score,
        keyword_score=result.keyword_score,
        fusion_score=result.fusion_score,
        rerank_score=result.rerank_score,
        vector_rank=result.vector_rank,
        keyword_rank=result.keyword_rank,
        start_char=result.start_char,
        end_char=result.end_char,
        page_start=result.page_start,
        page_end=result.page_end,
        heading_path=result.heading_path,
    )


def _successful_model_call(
    *,
    conversation_id: UUID,
    message_id: UUID,
    provider: LLMProvider,
    completion: LLMCompletion,
    latency_ms: int,
    settings: Settings,
    purpose: ModelCallPurpose,
) -> ModelCallLog:
    return ModelCallLog(
        conversation_id=conversation_id,
        message_id=message_id,
        provider=provider.provider_name,
        model=provider.model_name,
        purpose=purpose,
        status=ModelCallStatus.SUCCEEDED,
        input_tokens=completion.input_tokens,
        output_tokens=completion.output_tokens,
        total_tokens=completion.total_tokens,
        latency_ms=latency_ms,
        estimated_cost=_estimate_cost(completion, settings=settings),
        cost_currency=settings.llm_cost_currency,
        provider_request_id=completion.provider_request_id,
    )


def _failed_model_call(
    *,
    conversation_id: UUID,
    message_id: UUID | None,
    provider: LLMProvider,
    purpose: ModelCallPurpose,
    latency_ms: int,
    settings: Settings,
    error_code: str,
    error_message: str,
    completion: LLMCompletion | None = None,
) -> ModelCallLog:
    input_tokens = completion.input_tokens if completion is not None else 0
    output_tokens = completion.output_tokens if completion is not None else 0
    total_tokens = completion.total_tokens if completion is not None else 0
    return ModelCallLog(
        conversation_id=conversation_id,
        message_id=message_id,
        provider=provider.provider_name,
        model=provider.model_name,
        purpose=purpose,
        status=ModelCallStatus.FAILED,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        latency_ms=latency_ms,
        estimated_cost=(
            _estimate_cost(completion, settings=settings)
            if completion is not None
            else Decimal("0")
        ),
        cost_currency=settings.llm_cost_currency,
        provider_request_id=(completion.provider_request_id if completion is not None else None),
        error_code=error_code,
        error_message=error_message[:1000],
    )


def _estimate_cost(completion: LLMCompletion, *, settings: Settings) -> Decimal:
    raw_cost = (
        Decimal(completion.input_tokens) * settings.llm_input_cost_per_million_tokens
        + Decimal(completion.output_tokens) * settings.llm_output_cost_per_million_tokens
    ) / Decimal(1_000_000)
    return raw_cost.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)


def _elapsed_ms(started_at: float) -> int:
    return max(0, round((perf_counter() - started_at) * 1000))
