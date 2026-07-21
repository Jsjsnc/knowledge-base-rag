from dataclasses import dataclass, replace
from time import perf_counter
from uuid import UUID

from sqlalchemy import func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.document import Document, DocumentChunk, DocumentVersion
from app.rag.keyword import build_tsquery
from app.rag.rerankers import RerankProvider
from app.rag.retrieval import RetrievalMode


@dataclass(frozen=True, slots=True)
class RetrievalResult:
    chunk_id: UUID
    document_id: UUID
    document_version_id: UUID
    document_name: str
    score: float
    content: str
    start_char: int
    end_char: int
    page_start: int | None
    page_end: int | None
    heading_path: list[str] | None
    vector_score: float | None = None
    keyword_score: float | None = None
    fusion_score: float | None = None
    rerank_score: float | None = None
    vector_rank: int | None = None
    keyword_rank: int | None = None


VectorSearchResult = RetrievalResult


@dataclass(frozen=True, slots=True)
class RetrievalPipelineResult:
    mode: RetrievalMode
    results: tuple[RetrievalResult, ...]
    vector_candidate_count: int
    keyword_candidate_count: int
    rerank_provider: str | None = None
    rerank_model: str | None = None
    rerank_total_tokens: int = 0
    rerank_latency_ms: int | None = None
    rerank_request_id: str | None = None


async def vector_search(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    query_embedding: list[float],
    embedding_model: str,
    top_k: int,
    document_ids: frozenset[UUID] | None = None,
) -> list[RetrievalResult]:
    distance = DocumentChunk.embedding.cosine_distance(query_embedding).label("distance")
    statement = (
        select(DocumentChunk, DocumentVersion, Document, distance)
        .join(
            DocumentVersion,
            DocumentVersion.id == DocumentChunk.document_version_id,
        )
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            Document.knowledge_base_id == knowledge_base_id,
            DocumentChunk.embedding_model == embedding_model,
        )
        .order_by(distance, DocumentChunk.id)
        .limit(top_k)
    )
    if document_ids is not None:
        if not document_ids:
            return []
        statement = statement.where(Document.id.in_(document_ids))
    rows = (await session.execute(statement)).all()
    results: list[RetrievalResult] = []
    for rank, (chunk, version, document, raw_distance) in enumerate(rows, start=1):
        score = max(0.0, min(1.0, 1.0 - float(raw_distance)))
        results.append(
            _from_row(
                chunk=chunk,
                version=version,
                document=document,
                score=score,
                vector_score=score,
                vector_rank=rank,
            )
        )
    return results


async def keyword_search(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    query: str,
    top_k: int,
    document_ids: frozenset[UUID] | None = None,
) -> list[RetrievalResult]:
    query_text = build_tsquery(query)
    if not query_text:
        return []
    simple_config: ColumnElement[str] = literal_column("'simple'::regconfig")
    search_vector = func.to_tsvector(simple_config, DocumentChunk.search_tokens)
    ts_query = func.to_tsquery(simple_config, query_text)
    keyword_rank = func.ts_rank_cd(search_vector, ts_query, 32).label("keyword_rank")
    statement = (
        select(DocumentChunk, DocumentVersion, Document, keyword_rank)
        .join(
            DocumentVersion,
            DocumentVersion.id == DocumentChunk.document_version_id,
        )
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            Document.knowledge_base_id == knowledge_base_id,
            search_vector.op("@@")(ts_query),
        )
        .order_by(keyword_rank.desc(), DocumentChunk.id)
        .limit(top_k)
    )
    if document_ids is not None:
        if not document_ids:
            return []
        statement = statement.where(Document.id.in_(document_ids))
    rows = (await session.execute(statement)).all()
    return [
        _from_row(
            chunk=chunk,
            version=version,
            document=document,
            score=float(raw_rank),
            keyword_score=float(raw_rank),
            keyword_rank=rank,
        )
        for rank, (chunk, version, document, raw_rank) in enumerate(rows, start=1)
    ]


async def retrieve(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    query: str,
    mode: RetrievalMode,
    top_k: int,
    candidate_k: int,
    rrf_k: int,
    query_embedding: list[float] | None = None,
    embedding_model: str | None = None,
    rerank_provider: RerankProvider | None = None,
    document_ids: frozenset[UUID] | None = None,
) -> RetrievalPipelineResult:
    recall_k = max(top_k, candidate_k)
    vector_results: list[RetrievalResult] = []
    keyword_results: list[RetrievalResult] = []
    if mode.uses_vector:
        if query_embedding is None or embedding_model is None:
            raise ValueError("Vector retrieval requires a query embedding and model")
        vector_results = await vector_search(
            session,
            knowledge_base_id=knowledge_base_id,
            query_embedding=query_embedding,
            embedding_model=embedding_model,
            top_k=recall_k if mode is not RetrievalMode.VECTOR else top_k,
            document_ids=document_ids,
        )
    if mode.uses_keyword:
        keyword_results = await keyword_search(
            session,
            knowledge_base_id=knowledge_base_id,
            query=query,
            top_k=recall_k if mode is not RetrievalMode.KEYWORD else top_k,
            document_ids=document_ids,
        )

    if mode is RetrievalMode.VECTOR:
        results = tuple(vector_results[:top_k])
    elif mode is RetrievalMode.KEYWORD:
        results = tuple(keyword_results[:top_k])
    else:
        fused = reciprocal_rank_fusion(
            vector_results,
            keyword_results,
            rrf_k=rrf_k,
        )
        if not mode.uses_rerank:
            results = tuple(fused[:top_k])
        else:
            if rerank_provider is None:
                raise ValueError("hybrid_rerank mode requires a rerank provider")
            started_at = perf_counter()
            reranked = await rerank_provider.rerank(
                query=query,
                documents=[result.content for result in fused],
                top_n=top_k,
            )
            latency_ms = max(0, round((perf_counter() - started_at) * 1000))
            results = tuple(
                replace(
                    fused[item.index],
                    score=item.score,
                    rerank_score=item.score,
                )
                for item in reranked.scores
            )
            return RetrievalPipelineResult(
                mode=mode,
                results=results,
                vector_candidate_count=len(vector_results),
                keyword_candidate_count=len(keyword_results),
                rerank_provider=rerank_provider.provider_name,
                rerank_model=rerank_provider.model_name,
                rerank_total_tokens=reranked.total_tokens,
                rerank_latency_ms=latency_ms,
                rerank_request_id=reranked.provider_request_id,
            )

    return RetrievalPipelineResult(
        mode=mode,
        results=results,
        vector_candidate_count=len(vector_results),
        keyword_candidate_count=len(keyword_results),
    )


def reciprocal_rank_fusion(
    vector_results: list[RetrievalResult],
    keyword_results: list[RetrievalResult],
    *,
    rrf_k: int,
) -> list[RetrievalResult]:
    by_chunk: dict[UUID, RetrievalResult] = {}
    fusion_scores: dict[UUID, float] = {}
    for result in vector_results:
        by_chunk[result.chunk_id] = result
        fusion_scores[result.chunk_id] = fusion_scores.get(result.chunk_id, 0.0) + (
            1 / (rrf_k + (result.vector_rank or 0))
        )
    for result in keyword_results:
        current = by_chunk.get(result.chunk_id)
        if current is None:
            by_chunk[result.chunk_id] = result
        else:
            by_chunk[result.chunk_id] = replace(
                current,
                keyword_score=result.keyword_score,
                keyword_rank=result.keyword_rank,
            )
        fusion_scores[result.chunk_id] = fusion_scores.get(result.chunk_id, 0.0) + (
            1 / (rrf_k + (result.keyword_rank or 0))
        )

    fused = [
        replace(
            result,
            score=fusion_scores[chunk_id],
            fusion_score=fusion_scores[chunk_id],
        )
        for chunk_id, result in by_chunk.items()
    ]
    fused.sort(
        key=lambda result: (
            -float(result.fusion_score or 0),
            str(result.chunk_id),
        )
    )
    return fused


def is_result_relevant(
    result: RetrievalResult,
    *,
    min_vector_score: float,
    min_keyword_score: float,
    min_rerank_score: float,
) -> bool:
    if result.rerank_score is not None:
        return result.rerank_score >= min_rerank_score
    return bool(
        (result.vector_score is not None and result.vector_score >= min_vector_score)
        or (result.keyword_score is not None and result.keyword_score >= min_keyword_score)
    )


def _from_row(
    *,
    chunk: DocumentChunk,
    version: DocumentVersion,
    document: Document,
    score: float,
    vector_score: float | None = None,
    keyword_score: float | None = None,
    vector_rank: int | None = None,
    keyword_rank: int | None = None,
) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk.id,
        document_id=document.id,
        document_version_id=version.id,
        document_name=document.display_name,
        score=score,
        content=chunk.content,
        start_char=chunk.start_char,
        end_char=chunk.end_char,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        heading_path=chunk.heading_path,
        vector_score=vector_score,
        keyword_score=keyword_score,
        vector_rank=vector_rank,
        keyword_rank=keyword_rank,
    )
