from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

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
    CitationRead,
    ConversationMessageRead,
    ConversationMessagesResponse,
    ModelCallRead,
)
from app.services import chat as chat_service
from app.services import knowledge_base as knowledge_base_service

router = APIRouter()
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post(
    "/knowledge-bases/{knowledge_base_id}/chat",
    response_model=ChatResponse,
    summary="使用知识库证据生成带引用的回答",
)
async def chat_with_knowledge_base(
    knowledge_base_id: UUID,
    request: ChatRequest,
    session: DatabaseSession,
) -> ChatResponse:
    knowledge_base = await knowledge_base_service.get_knowledge_base(
        session,
        knowledge_base_id,
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    settings = get_settings()
    mode = RetrievalMode(settings.retrieval_mode)
    try:
        embedding_provider = (
            create_embedding_provider(settings) if mode.uses_vector else None
        )
        rerank_provider = (
            create_rerank_provider(settings) if mode.uses_rerank else None
        )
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

    return ChatResponse(
        conversation_id=result.conversation.id,
        user_message_id=result.user_message.id,
        assistant_message_id=result.assistant_message.id,
        answer=result.assistant_message.content,
        refused=result.assistant_message.is_refusal,
        refusal_reason=result.assistant_message.refusal_reason,
        retrieval_mode=result.retrieval.mode,
        rerank_provider=result.retrieval.rerank_provider,
        rerank_model=result.retrieval.rerank_model,
        rerank_total_tokens=result.retrieval.rerank_total_tokens,
        rerank_latency_ms=result.retrieval.rerank_latency_ms,
        citations=[
            CitationRead.model_validate(citation) for citation in result.citations
        ],
        model_call=(
            ModelCallRead.model_validate(result.model_call)
            if result.model_call is not None
            else None
        ),
    )


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=ConversationMessagesResponse,
    summary="查询会话消息、引用和模型调用记录",
)
async def get_conversation_messages(
    conversation_id: UUID,
    session: DatabaseSession,
) -> ConversationMessagesResponse:
    conversation = await chat_service.get_conversation(session, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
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
                refused=item.message.is_refusal,
                refusal_reason=item.message.refusal_reason,
                retrieval_mode=item.message.retrieval_mode,
                rerank_model=item.message.rerank_model,
                citations=[
                    CitationRead.model_validate(citation)
                    for citation in item.citations
                ],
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
