from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.db.base import Base
from app.models import (
    Conversation,
    KnowledgeBase,
    Message,
    MessageRole,
    ModelCallLog,
    ModelCallPurpose,
    ModelCallStatus,
)
from app.rag.embeddings import LocalHashEmbeddingProvider
from app.rag.exceptions import LLMProviderError
from app.rag.llms import LLMChatMessage, LLMCompletion, LLMStreamChunk
from app.rag.retrieval import RetrievalMode
from app.services import chat as chat_service
from app.services.retrieval import RetrievalPipelineResult, VectorSearchResult


class StubLLMProvider:
    def __init__(self, answer: str, *, rewrite: str | None = None) -> None:
        self.answer = answer
        self.rewrite = rewrite
        self.call_count = 0
        self.messages: list[LLMChatMessage] = []

    @property
    def provider_name(self) -> str:
        return "test_stub"

    @property
    def model_name(self) -> str:
        return "test-model"

    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion:
        self.call_count += 1
        self.messages = messages
        content = (
            self.rewrite
            if self.rewrite is not None and "检索查询改写器" in messages[0].content
            else self.answer
        )
        return LLMCompletion(
            content=content,
            input_tokens=100,
            output_tokens=20,
            total_tokens=120,
            provider_request_id="stub-request",
        )

    async def stream(self, messages: list[LLMChatMessage]):  # type: ignore[no-untyped-def]
        self.call_count += 1
        self.messages = messages
        for delta in ["报销必须", "提交有效发票 [S1]。"]:
            yield LLMStreamChunk(delta=delta)
        yield LLMStreamChunk(
            completion=LLMCompletion(
                content="报销必须提交有效发票 [S1]。",
                input_tokens=100,
                output_tokens=20,
                total_tokens=120,
                provider_request_id="stub-stream-request",
            )
        )


class FailingLLMProvider(StubLLMProvider):
    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion:
        self.call_count += 1
        raise LLMProviderError("simulated provider failure")


class RewriteFailingLLMProvider(StubLLMProvider):
    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion:
        if "检索查询改写器" in messages[0].content:
            self.call_count += 1
            raise LLMProviderError("simulated rewrite failure")
        return await super().complete(messages)


class FailingStreamLLMProvider(StubLLMProvider):
    async def stream(self, messages: list[LLMChatMessage]):  # type: ignore[no-untyped-def]
        self.call_count += 1
        yield LLMStreamChunk(delta="尚未完成的回答")
        raise LLMProviderError("simulated stream failure")


class InvalidCitationStreamLLMProvider(StubLLMProvider):
    async def stream(self, messages: list[LLMChatMessage]):  # type: ignore[no-untyped-def]
        self.call_count += 1
        yield LLMStreamChunk(delta="没有引用的回答")
        yield LLMStreamChunk(
            completion=LLMCompletion(
                content="没有引用的回答",
                input_tokens=30,
                output_tokens=8,
                total_tokens=38,
            )
        )


class MisalignedCitationStreamLLMProvider(StubLLMProvider):
    async def stream(self, messages: list[LLMChatMessage]):  # type: ignore[no-untyped-def]
        self.call_count += 1
        self.messages = messages
        answer = "员工应在费用发生后的30个自然日内提交报销申请。[S2]"
        for delta in ["员工应在费用发生后的30个自然日内", "提交报销申请。[S2]"]:
            yield LLMStreamChunk(delta=delta)
        yield LLMStreamChunk(
            completion=LLMCompletion(
                content=answer,
                input_tokens=100,
                output_tokens=20,
                total_tokens=120,
                provider_request_id="stub-alignment-stream-request",
            )
        )


def make_search_result(
    *,
    score: float,
    content: str = "员工报销时必须提交有效发票。",
    vector_rank: int = 1,
) -> VectorSearchResult:
    return VectorSearchResult(
        chunk_id=uuid4(),
        document_id=uuid4(),
        document_version_id=uuid4(),
        document_name="报销制度.md",
        score=score,
        content=content,
        start_char=0,
        end_char=len(content),
        page_start=None,
        page_end=None,
        heading_path=["票据要求"],
        vector_score=score,
        vector_rank=vector_rank,
    )


def make_retrieval_result(*, score: float) -> RetrievalPipelineResult:
    return RetrievalPipelineResult(
        mode=RetrievalMode.VECTOR,
        results=(make_search_result(score=score),),
        vector_candidate_count=1,
        keyword_candidate_count=0,
    )


def make_alignment_retrieval_result() -> RetrievalPipelineResult:
    direct_content = "员工应在费用发生后的30个自然日内提交报销申请。"
    indirect_content = "退回补正不会重新计算最初的30个自然日报销期限。"
    return RetrievalPipelineResult(
        mode=RetrievalMode.VECTOR,
        results=(
            make_search_result(
                score=0.9,
                content=direct_content,
            ),
            make_search_result(
                score=0.8,
                content=indirect_content,
                vector_rank=2,
            ),
        ),
        vector_candidate_count=2,
        keyword_candidate_count=0,
    )


@pytest.fixture
async def session_factory():  # type: ignore[no-untyped-def]
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        yield factory
    finally:
        await engine.dispose()


def make_settings() -> Settings:
    return Settings(
        _env_file=None,
        embedding_provider="local_hash",
        embedding_model="local-hash-v1",
        retrieval_mode="vector",
        rag_min_relevance_score=0.5,
        rag_context_max_chars=2000,
        rag_history_message_limit=6,
        llm_input_cost_per_million_tokens=Decimal("2"),
        llm_output_cost_per_million_tokens=Decimal("6"),
        llm_cost_currency="CNY",
    )


@pytest.mark.asyncio
async def test_list_and_delete_conversations_are_scoped_to_user_and_knowledge_base(
    session_factory,  # type: ignore[no-untyped-def]
) -> None:
    owner_id = uuid4()
    other_user_id = uuid4()
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(name="conversation-list")
        other_knowledge_base = KnowledgeBase(name="conversation-list-other")
        session.add_all([knowledge_base, other_knowledge_base])
        await session.flush()
        owned = Conversation(
            knowledge_base_id=knowledge_base.id,
            user_id=owner_id,
            title="报销票据要求",
        )
        other_user = Conversation(
            knowledge_base_id=knowledge_base.id,
            user_id=other_user_id,
            title="其他用户会话",
        )
        other_knowledge = Conversation(
            knowledge_base_id=other_knowledge_base.id,
            user_id=owner_id,
            title="其他知识库会话",
        )
        session.add_all([owned, other_user, other_knowledge])
        await session.flush()
        session.add_all(
            [
                Message(
                    conversation_id=owned.id,
                    role=MessageRole.USER,
                    turn_index=1,
                    content="报销需要什么？",
                ),
                Message(
                    conversation_id=owned.id,
                    role=MessageRole.ASSISTANT,
                    turn_index=1,
                    content="需要发票。",
                ),
            ]
        )
        await session.commit()

        summaries = await chat_service.list_conversations(
            session,
            knowledge_base_id=knowledge_base.id,
            user_id=owner_id,
        )
        await chat_service.delete_conversation(session, owned)
        deleted = await chat_service.get_conversation(session, owned.id, user_id=owner_id)

    assert len(summaries) == 1
    assert summaries[0].conversation.id == owned.id
    assert summaries[0].message_count == 2
    assert deleted is None


@pytest.mark.asyncio
async def test_answer_question_persists_valid_citation_and_usage(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    retrieval_queries: list[str] = []

    async def recording_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        retrieval_queries.append(kwargs["query"])
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", recording_retrieve)
    llm = StubLLMProvider(
        "报销必须提交有效发票 [S1]。",
        rewrite="报销票据要求适用于谁？",
    )
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()

        result = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question="报销需要什么票据？",
            conversation_id=None,
            top_k=5,
            embedding_provider=LocalHashEmbeddingProvider(),
            rerank_provider=None,
            llm_provider=llm,
            settings=make_settings(),
        )
        follow_up = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question="这项要求适用于谁？",
            conversation_id=result.conversation.id,
            top_k=5,
            embedding_provider=LocalHashEmbeddingProvider(),
            rerank_provider=None,
            llm_provider=llm,
            settings=make_settings(),
        )
        history = await chat_service.list_conversation_messages(
            session,
            conversation_id=result.conversation.id,
        )

    assert result.assistant_message.is_refusal is False
    assert result.citations[0].source_index == 1
    assert result.citations[0].document_name == "报销制度.md"
    assert result.model_call is not None
    assert result.model_call.estimated_cost == Decimal("0.00032000")
    assert result.model_call.total_tokens == 120
    assert follow_up.conversation.id == result.conversation.id
    assert llm.call_count == 3
    assert retrieval_queries == ["报销需要什么票据？", "报销票据要求适用于谁？"]
    assert follow_up.retrieval_query == "报销票据要求适用于谁？"
    assert follow_up.user_message.content == "这项要求适用于谁？"
    assert follow_up.user_message.retrieval_query == "报销票据要求适用于谁？"
    assert follow_up.query_rewrite_call is not None
    assert follow_up.query_rewrite_call.purpose == ModelCallPurpose.QUERY_REWRITE
    assert [message.role for message in llm.messages] == [
        "system",
        "user",
        "assistant",
        "user",
    ]
    assert len(history) == 4


@pytest.mark.asyncio
async def test_answer_question_aligns_single_citation_and_audits_raw_answer(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_alignment_retrieval_result()

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    raw_answer = "员工应在费用发生后的30个自然日内提交报销申请。[S2]"
    llm = StubLLMProvider(raw_answer)
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-citation-alignment",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()

        result = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question="费用产生后，一个月内的提交要求是什么？",
            conversation_id=None,
            top_k=5,
            embedding_provider=LocalHashEmbeddingProvider(),
            rerank_provider=None,
            llm_provider=llm,
            settings=make_settings(),
        )
        persisted = await session.get(Message, result.assistant_message.id)

    assert result.assistant_message.content.endswith("[S1]")
    assert result.assistant_message.raw_model_content == raw_answer
    assert result.assistant_message.citation_alignment_applied is True
    assert [citation.source_index for citation in result.citations] == [1]
    assert persisted is not None
    assert persisted.raw_model_content == raw_answer
    assert persisted.citation_alignment_applied is True


@pytest.mark.asyncio
async def test_query_rewrite_failure_falls_back_to_original_question(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    retrieval_queries: list[str] = []

    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        retrieval_queries.append(kwargs["query"])
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = RewriteFailingLLMProvider("报销必须提交有效发票 [S1]。")
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-rewrite-fallback",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()
        first = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question="报销需要什么票据？",
            conversation_id=None,
            top_k=5,
            embedding_provider=LocalHashEmbeddingProvider(),
            rerank_provider=None,
            llm_provider=llm,
            settings=make_settings(),
        )
        follow_up = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question="它适用于谁？",
            conversation_id=first.conversation.id,
            top_k=5,
            embedding_provider=LocalHashEmbeddingProvider(),
            rerank_provider=None,
            llm_provider=llm,
            settings=make_settings(),
        )

    assert retrieval_queries[-1] == "它适用于谁？"
    assert follow_up.retrieval_query == "它适用于谁？"
    assert follow_up.assistant_message.is_refusal is False
    assert follow_up.query_rewrite_call is not None
    assert follow_up.query_rewrite_call.status == ModelCallStatus.FAILED
    assert follow_up.query_rewrite_call.error_code == "LLM_PROVIDER_ERROR"


@pytest.mark.asyncio
async def test_stream_persists_only_after_complete_and_emits_citation(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = StubLLMProvider("unused")
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-stream",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()
        events = [
            event
            async for event in chat_service.stream_answer_question(
                session,
                knowledge_base=knowledge_base,
                question="报销需要什么票据？",
                conversation_id=None,
                top_k=5,
                embedding_provider=LocalHashEmbeddingProvider(),
                rerank_provider=None,
                llm_provider=llm,
                settings=make_settings(),
            )
        ]
        messages = list((await session.scalars(select(Message))).all())

    assert [event.event for event in events] == [
        "status",
        "status",
        "delta",
        "delta",
        "citation",
        "done",
    ]
    assert [message.role for message in messages] == [
        MessageRole.USER,
        MessageRole.ASSISTANT,
    ]
    done = events[-1].data
    assert isinstance(done, chat_service.AnswerResult)
    generating_status = events[1].data
    assert isinstance(generating_status, dict)
    assert generating_status["conversation_id"] == done.conversation.id
    assert done.model_call is not None
    assert done.model_call.purpose == ModelCallPurpose.ANSWER_GENERATION


@pytest.mark.asyncio
async def test_stream_failure_does_not_persist_partial_assistant_message(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = FailingStreamLLMProvider("unused")
    emitted_events: list[chat_service.AnswerStreamEvent] = []
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-stream-failure",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()
        with pytest.raises(LLMProviderError, match="simulated stream failure"):
            async for event in chat_service.stream_answer_question(
                session,
                knowledge_base=knowledge_base,
                question="报销需要什么票据？",
                conversation_id=None,
                top_k=5,
                embedding_provider=LocalHashEmbeddingProvider(),
                rerank_provider=None,
                llm_provider=llm,
                settings=make_settings(),
            ):
                emitted_events.append(event)
        messages = list((await session.scalars(select(Message))).all())
        logs = list((await session.scalars(select(ModelCallLog))).all())

    assert any(event.event == "delta" for event in emitted_events)
    assert [message.role for message in messages] == [MessageRole.USER]
    assert logs[0].status == ModelCallStatus.FAILED
    assert logs[0].purpose == ModelCallPurpose.ANSWER_GENERATION


@pytest.mark.asyncio
async def test_stream_invalid_citation_resets_visible_answer_to_refusal(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = InvalidCitationStreamLLMProvider("unused")
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-stream-reset",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()
        events = [
            event
            async for event in chat_service.stream_answer_question(
                session,
                knowledge_base=knowledge_base,
                question="报销需要什么票据？",
                conversation_id=None,
                top_k=5,
                embedding_provider=LocalHashEmbeddingProvider(),
                rerank_provider=None,
                llm_provider=llm,
                settings=make_settings(),
            )
        ]

    assert "answer_reset" in [event.event for event in events]
    assert "citation" not in [event.event for event in events]
    done = events[-1].data
    assert isinstance(done, chat_service.AnswerResult)
    assert done.assistant_message.is_refusal is True
    assert done.assistant_message.refusal_reason == "INVALID_MODEL_CITATIONS"


@pytest.mark.asyncio
async def test_stream_citation_alignment_emits_auditable_answer_reset(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_alignment_retrieval_result()

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = MisalignedCitationStreamLLMProvider("unused")
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-stream-citation-alignment",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()
        events = [
            event
            async for event in chat_service.stream_answer_question(
                session,
                knowledge_base=knowledge_base,
                question="费用产生后，一个月内的提交要求是什么？",
                conversation_id=None,
                top_k=5,
                embedding_provider=LocalHashEmbeddingProvider(),
                rerank_provider=None,
                llm_provider=llm,
                settings=make_settings(),
            )
        ]

    reset = next(event for event in events if event.event == "answer_reset")
    assert reset.data == {
        "answer": "员工应在费用发生后的30个自然日内提交报销申请。[S1]",
        "reason": "CITATION_ALIGNMENT",
    }
    assert [event.event for event in events][-3:] == [
        "answer_reset",
        "citation",
        "done",
    ]
    done = events[-1].data
    assert isinstance(done, chat_service.AnswerResult)
    assert done.assistant_message.raw_model_content.endswith("[S2]")
    assert done.assistant_message.citation_alignment_applied is True
    assert done.citations[0].source_index == 1


@pytest.mark.asyncio
async def test_low_relevance_refuses_without_calling_llm(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_retrieval_result(score=0.1)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = StubLLMProvider("不应调用 [S1]")
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-refusal",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()

        result = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question="知识库中不存在的问题",
            conversation_id=None,
            top_k=5,
            embedding_provider=LocalHashEmbeddingProvider(),
            rerank_provider=None,
            llm_provider=llm,
            settings=make_settings(),
        )

    assert result.assistant_message.is_refusal is True
    assert result.assistant_message.refusal_reason == "INSUFFICIENT_RETRIEVAL_SCORE"
    assert result.model_call is None
    assert llm.call_count == 0


@pytest.mark.asyncio
async def test_answer_without_valid_citation_is_downgraded_to_refusal(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = StubLLMProvider("报销必须提交有效发票。")
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-invalid-citation",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()

        result = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question="报销需要什么票据？",
            conversation_id=None,
            top_k=5,
            embedding_provider=LocalHashEmbeddingProvider(),
            rerank_provider=None,
            llm_provider=llm,
            settings=make_settings(),
        )

    assert result.assistant_message.is_refusal is True
    assert result.assistant_message.refusal_reason == "INVALID_MODEL_CITATIONS"
    assert result.citations == ()
    assert result.model_call is not None
    assert llm.call_count == 1


@pytest.mark.asyncio
async def test_llm_failure_is_audited_before_error_is_returned(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = FailingLLMProvider("unused")
    async with session_factory() as session:
        knowledge_base = KnowledgeBase(
            name="test-provider-failure",
            embedding_model="local-hash-v1",
            embedding_dimension=1024,
        )
        session.add(knowledge_base)
        await session.commit()

        with pytest.raises(LLMProviderError, match="simulated provider failure"):
            await chat_service.answer_question(
                session,
                knowledge_base=knowledge_base,
                question="报销需要什么票据？",
                conversation_id=None,
                top_k=5,
                embedding_provider=LocalHashEmbeddingProvider(),
                rerank_provider=None,
                llm_provider=llm,
                settings=make_settings(),
            )
        logs = list((await session.scalars(select(ModelCallLog))).all())

    assert llm.call_count == 1
    assert len(logs) == 1
    assert logs[0].status == ModelCallStatus.FAILED
    assert logs[0].error_code == "LLM_PROVIDER_ERROR"
    assert logs[0].message_id is None
