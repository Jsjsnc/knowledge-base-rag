from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import CurrentUser, require_knowledge_base_access
from app.core.config import get_settings
from app.db.session import get_db_session
from app.ingestion.exceptions import EmbeddingProviderError
from app.rag.embeddings import create_embedding_provider
from app.rag.exceptions import RerankProviderError
from app.rag.rerankers import create_rerank_provider
from app.rag.retrieval import RetrievalMode
from app.schemas.retrieval import (
    VectorSearchHit,
    VectorSearchRequest,
    VectorSearchResponse,
)
from app.services.retrieval import retrieve
from app.services.retrieval_cache import RetrievalCache, RetrievalCacheKey

router = APIRouter()
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post(
    "/knowledge-bases/{knowledge_base_id}/search",
    response_model=VectorSearchResponse,
    summary="在知识库中执行可解释的多模式检索",
)
async def search_knowledge_base(
    knowledge_base_id: UUID,
    request: VectorSearchRequest,
    http_request: Request,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> VectorSearchResponse:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
    )
    knowledge_base = access.knowledge_base

    settings = get_settings()
    mode = request.mode or RetrievalMode(settings.retrieval_mode)
    top_k = request.top_k or settings.retrieval_top_k
    query_embedding: list[float] | None = None
    embedding_model: str | None = None
    rerank_provider = None
    try:
        if mode.uses_vector:
            embedding_provider = create_embedding_provider(settings)
            if knowledge_base.embedding_model not in {
                None,
                embedding_provider.model_name,
            }:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=("Knowledge base must be reindexed with the configured embedding model"),
                )
            embedding_model = embedding_provider.model_name
        if mode.uses_rerank:
            rerank_provider = create_rerank_provider(settings)

        cache = RetrievalCache(
            http_request.app.state.redis,
            enabled=settings.retrieval_cache_enabled,
            ttl_seconds=settings.retrieval_cache_ttl_seconds,
        )
        cache_key = RetrievalCacheKey(
            knowledge_base_id=knowledge_base_id,
            query=request.query,
            mode=mode.value,
            top_k=top_k,
            candidate_k=settings.retrieval_candidate_k,
            rrf_k=settings.retrieval_rrf_k,
            embedding_model=embedding_model,
            rerank_provider=(rerank_provider.provider_name if rerank_provider else None),
            rerank_model=(rerank_provider.model_name if rerank_provider else None),
            permission_scope=access.cache_scope,
        )
        cached = await cache.get(cache_key)
        if cached is not None:
            return cached

        if mode.uses_vector:
            query_embedding = await embedding_provider.embed_query(request.query)
        result = await retrieve(
            session,
            knowledge_base_id=knowledge_base_id,
            query=request.query,
            mode=mode,
            top_k=top_k,
            candidate_k=settings.retrieval_candidate_k,
            rrf_k=settings.retrieval_rrf_k,
            query_embedding=query_embedding,
            embedding_model=embedding_model,
            rerank_provider=rerank_provider,
            document_ids=access.allowed_document_ids,
        )
    except (EmbeddingProviderError, RerankProviderError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    response = VectorSearchResponse(
        query=request.query,
        mode=result.mode,
        embedding_model=embedding_model,
        vector_candidate_count=result.vector_candidate_count,
        keyword_candidate_count=result.keyword_candidate_count,
        rerank_provider=result.rerank_provider,
        rerank_model=result.rerank_model,
        rerank_total_tokens=result.rerank_total_tokens,
        rerank_latency_ms=result.rerank_latency_ms,
        rerank_request_id=result.rerank_request_id,
        results=[
            VectorSearchHit.model_validate(item, from_attributes=True) for item in result.results
        ],
    )
    await cache.set(cache_key, response)
    return response
