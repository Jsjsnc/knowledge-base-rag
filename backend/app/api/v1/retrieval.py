from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.services import knowledge_base as knowledge_base_service
from app.services.retrieval import retrieve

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
    session: DatabaseSession,
) -> VectorSearchResponse:
    knowledge_base = await knowledge_base_service.get_knowledge_base(
        session,
        knowledge_base_id,
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    settings = get_settings()
    mode = request.mode or RetrievalMode(settings.retrieval_mode)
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
                    detail=(
                        "Knowledge base must be reindexed with the configured "
                        "embedding model"
                    ),
                )
            query_embedding = await embedding_provider.embed_query(request.query)
            embedding_model = embedding_provider.model_name
        if mode.uses_rerank:
            rerank_provider = create_rerank_provider(settings)
        result = await retrieve(
            session,
            knowledge_base_id=knowledge_base_id,
            query=request.query,
            mode=mode,
            top_k=request.top_k or settings.retrieval_top_k,
            candidate_k=settings.retrieval_candidate_k,
            rrf_k=settings.retrieval_rrf_k,
            query_embedding=query_embedding,
            embedding_model=embedding_model,
            rerank_provider=rerank_provider,
        )
    except (EmbeddingProviderError, RerankProviderError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    return VectorSearchResponse(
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
            VectorSearchHit.model_validate(item, from_attributes=True)
            for item in result.results
        ],
    )
