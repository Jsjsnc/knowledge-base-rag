import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import CurrentUser, require_knowledge_base_access
from app.core.config import get_settings
from app.db.session import get_db_session
from app.ingestion.exceptions import EmbeddingProviderError
from app.rag.embeddings import create_embedding_provider
from app.rag.exceptions import (
    ConversationNotFoundError,
    ConversationScopeError,
    KnowledgeBaseIndexMismatchError,
    LLMProviderError,
    RerankProviderError,
)
from app.rag.llms import create_llm_provider
from app.rag.rerankers import create_rerank_provider
from app.rag.retrieval import RetrievalMode
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ChatStreamAnswerResetData,
    ChatStreamDeltaData,
    ChatStreamErrorData,
    ChatStreamStatusData,
    CitationRead,
    ConversationMessageRead,
    ConversationMessagesResponse,
    ConversationSummaryRead,
    ModelCallRead,
)
from app.services import chat as chat_service

router = APIRouter()
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.get(
    "/knowledge-bases/{knowledge_base_id}/conversations",
    response_model=list[ConversationSummaryRead],
    summary="查询当前用户在知识库中的会话",
)
async def list_knowledge_base_conversations(
    knowledge_base_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> list[ConversationSummaryRead]:
    await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
    )
    results = await chat_service.list_conversations(
        session,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
    )
    return [
        ConversationSummaryRead(
            id=item.conversation.id,
            knowledge_base_id=item.conversation.knowledge_base_id,
            title=item.conversation.title,
            message_count=item.message_count,
            created_at=item.conversation.created_at,
            updated_at=item.conversation.updated_at,
        )
        for item in results
    ]


@router.post(
    "/knowledge-bases/{knowledge_base_id}/chat",
    response_model=ChatResponse,
    summary="使用知识库证据生成带引用的回答",
)
async def chat_with_knowledge_base(
    knowledge_base_id: UUID,
    request: ChatRequest,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> ChatResponse:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
    )
    knowledge_base = access.knowledge_base

    settings = get_settings()
    mode = RetrievalMode(settings.retrieval_mode)
    try:
        embedding_provider = create_embedding_provider(settings) if mode.uses_vector else None
        rerank_provider = create_rerank_provider(settings) if mode.uses_rerank else None
        llm_provider = create_llm_provider(settings)
        result = await chat_service.answer_question(
            session,
            knowledge_base=knowledge_base,
            question=request.question.strip(),
            conversation_id=request.conversation_id,
            top_k=request.top_k or settings.retrieval_top_k,
            embedding_provider=embedding_provider,
            rerank_provider=rerank_provider,
            llm_provider=llm_provider,
            settings=settings,
            user_id=current_user.id,
            document_ids=access.allowed_document_ids,
        )
    except ConversationNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (ConversationScopeError, KnowledgeBaseIndexMismatchError) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (EmbeddingProviderError, LLMProviderError, RerankProviderError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    return _answer_response(result)


@router.post(
    "/knowledge-bases/{knowledge_base_id}/chat/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "SSE events: status, delta, answer_reset, citation, done, error",
            "content": {"text/event-stream": {}},
        }
    },
    summary="使用SSE流式生成带引用的RAG回答",
)
async def stream_chat_with_knowledge_base(
    knowledge_base_id: UUID,
    request: ChatRequest,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> StreamingResponse:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
    )
    knowledge_base = access.knowledge_base

    settings = get_settings()
    mode = RetrievalMode(settings.retrieval_mode)
    try:
        embedding_provider = create_embedding_provider(settings) if mode.uses_vector else None
        rerank_provider = create_rerank_provider(settings) if mode.uses_rerank else None
        llm_provider = create_llm_provider(settings)
    except (EmbeddingProviderError, LLMProviderError, RerankProviderError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for stream_event in chat_service.stream_answer_question(
                session,
                knowledge_base=knowledge_base,
                question=request.question.strip(),
                conversation_id=request.conversation_id,
                top_k=request.top_k or settings.retrieval_top_k,
                embedding_provider=embedding_provider,
                rerank_provider=rerank_provider,
                llm_provider=llm_provider,
                settings=settings,
                user_id=current_user.id,
                document_ids=access.allowed_document_ids,
            ):
                yield _serialize_domain_event(stream_event)
        except (
            ConversationNotFoundError,
            ConversationScopeError,
            KnowledgeBaseIndexMismatchError,
        ) as error:
            yield _serialize_sse(
                "error",
                ChatStreamErrorData(
                    code=error.code,
                    message=str(error),
                    retryable=False,
                ).model_dump(),
            )
        except (
            EmbeddingProviderError,
            LLMProviderError,
            RerankProviderError,
        ) as error:
            yield _serialize_sse(
                "error",
                ChatStreamErrorData(
                    code=error.code,
                    message=str(error),
                    retryable=True,
                ).model_dump(),
            )
        except Exception:
            yield _serialize_sse(
                "error",
                ChatStreamErrorData(
                    code="INTERNAL_STREAM_ERROR",
                    message="Streaming response failed unexpectedly",
                    retryable=False,
                ).model_dump(),
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=ConversationMessagesResponse,
    summary="查询会话消息、引用和模型调用记录",
)
async def get_conversation_messages(
    conversation_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> ConversationMessagesResponse:
    conversation = await chat_service.get_conversation(
        session,
        conversation_id,
        user_id=current_user.id,
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await require_knowledge_base_access(
        session,
        knowledge_base_id=conversation.knowledge_base_id,
        user=current_user,
    )
    results = await chat_service.list_conversation_messages(
        session,
        conversation_id=conversation_id,
    )
    return ConversationMessagesResponse(
        conversation_id=conversation.id,
        knowledge_base_id=conversation.knowledge_base_id,
        title=conversation.title,
        messages=[
            ConversationMessageRead(
                id=item.message.id,
                turn_index=item.message.turn_index,
                role=item.message.role,
                content=item.message.content,
                raw_model_content=item.message.raw_model_content,
                citation_alignment_applied=(item.message.citation_alignment_applied),
                retrieval_query=item.message.retrieval_query,
                refused=item.message.is_refusal,
                refusal_reason=item.message.refusal_reason,
                retrieval_mode=item.message.retrieval_mode,
                rerank_model=item.message.rerank_model,
                citations=[CitationRead.model_validate(citation) for citation in item.citations],
                model_call=(
                    ModelCallRead.model_validate(item.model_call)
                    if item.model_call is not None
                    else None
                ),
                created_at=item.message.created_at,
            )
            for item in results
        ],
    )


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除当前用户的会话",
)
async def delete_conversation(
    conversation_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> None:
    conversation = await chat_service.get_conversation(
        session,
        conversation_id,
        user_id=current_user.id,
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await require_knowledge_base_access(
        session,
        knowledge_base_id=conversation.knowledge_base_id,
        user=current_user,
    )
    await chat_service.delete_conversation(session, conversation)


def _answer_response(result: chat_service.AnswerResult) -> ChatResponse:
    return ChatResponse(
        conversation_id=result.conversation.id,
        user_message_id=result.user_message.id,
        assistant_message_id=result.assistant_message.id,
        answer=result.assistant_message.content,
        raw_model_answer=result.assistant_message.raw_model_content,
        citation_alignment_applied=(result.assistant_message.citation_alignment_applied),
        retrieval_query=result.retrieval_query,
        refused=result.assistant_message.is_refusal,
        refusal_reason=result.assistant_message.refusal_reason,
        retrieval_mode=result.retrieval.mode,
        rerank_provider=result.retrieval.rerank_provider,
        rerank_model=result.retrieval.rerank_model,
        rerank_total_tokens=result.retrieval.rerank_total_tokens,
        rerank_latency_ms=result.retrieval.rerank_latency_ms,
        citations=[CitationRead.model_validate(citation) for citation in result.citations],
        query_rewrite_call=(
            ModelCallRead.model_validate(result.query_rewrite_call)
            if result.query_rewrite_call is not None
            else None
        ),
        model_call=(
            ModelCallRead.model_validate(result.model_call)
            if result.model_call is not None
            else None
        ),
    )


def _serialize_domain_event(event: chat_service.AnswerStreamEvent) -> str:
    if event.event == "status":
        data = ChatStreamStatusData.model_validate(event.data).model_dump(
            mode="json",
            exclude_none=True,
        )
    elif event.event == "delta":
        data = ChatStreamDeltaData.model_validate(event.data).model_dump()
    elif event.event == "answer_reset":
        data = ChatStreamAnswerResetData.model_validate(event.data).model_dump()
    elif event.event == "citation":
        data = CitationRead.model_validate(event.data).model_dump(mode="json")
    elif event.event == "done":
        if not isinstance(event.data, chat_service.AnswerResult):
            raise TypeError("done event must contain an AnswerResult")
        data = _answer_response(event.data).model_dump(mode="json")
    else:
        raise ValueError(f"Unsupported stream event: {event.event}")
    return _serialize_sse(event.event, data)


def _serialize_sse(event: str, data: object) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n"
