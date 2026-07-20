from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db_session
from app.ingestion.exceptions import EmbeddingProviderError
from app.rag.embeddings import create_embedding_provider
from app.schemas.retrieval import (
    VectorSearchHit,
    VectorSearchRequest,
    VectorSearchResponse,
)
from app.services import knowledge_base as knowledge_base_service
from app.services.retrieval import vector_search

router = APIRouter()
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post(
    "/knowledge-bases/{knowledge_base_id}/search",
    response_model=VectorSearchResponse,
    summary="在知识库中执行向量检索",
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
    try:
        provider = create_embedding_provider(settings)
        query_embedding = await provider.embed_query(request.query)
    except EmbeddingProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    if knowledge_base.embedding_model not in {None, provider.model_name}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Knowledge base must be reindexed with the configured embedding model",
        )

    results = await vector_search(
        session,
        knowledge_base_id=knowledge_base_id,
        query_embedding=query_embedding,
        embedding_model=provider.model_name,
        top_k=request.top_k or settings.retrieval_top_k,
    )
    return VectorSearchResponse(
        query=request.query,
        embedding_model=provider.model_name,
        results=[
            VectorSearchHit.model_validate(result, from_attributes=True)
            for result in results
        ],
    )
