from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.db.base import Base
from app.models import KnowledgeBase, ModelCallLog, ModelCallStatus
from app.rag.embeddings import LocalHashEmbeddingProvider
from app.rag.exceptions import LLMProviderError
from app.rag.llms import LLMChatMessage, LLMCompletion
from app.rag.retrieval import RetrievalMode
from app.services import chat as chat_service
from app.services.retrieval import RetrievalPipelineResult, VectorSearchResult


class StubLLMProvider:
    def __init__(self, answer: str) -> None:
        self.answer = answer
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
        return LLMCompletion(
            content=self.answer,
            input_tokens=100,
            output_tokens=20,
            total_tokens=120,
            provider_request_id="stub-request",
        )


class FailingLLMProvider(StubLLMProvider):
    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion:
        self.call_count += 1
        raise LLMProviderError("simulated provider failure")


def make_search_result(*, score: float) -> VectorSearchResult:
    content = "员工报销时必须提交有效发票。"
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
        vector_rank=1,
    )


def make_retrieval_result(*, score: float) -> RetrievalPipelineResult:
    return RetrievalPipelineResult(
        mode=RetrievalMode.VECTOR,
        results=(make_search_result(score=score),),
        vector_candidate_count=1,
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
async def test_answer_question_persists_valid_citation_and_usage(
    session_factory,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_retrieve(*args, **kwargs):  # type: ignore[no-untyped-def]
        return make_retrieval_result(score=0.9)

    monkeypatch.setattr(chat_service, "retrieve", fake_retrieve)
    llm = StubLLMProvider("报销必须提交有效发票 [S1]。")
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
    assert llm.call_count == 2
    assert [message.role for message in llm.messages] == [
        "system",
        "user",
        "assistant",
        "user",
    ]
    assert len(history) == 4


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
