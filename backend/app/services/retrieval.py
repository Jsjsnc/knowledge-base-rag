from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentChunk, DocumentVersion


@dataclass(frozen=True, slots=True)
class VectorSearchResult:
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


async def vector_search(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    query_embedding: list[float],
    embedding_model: str,
    top_k: int,
) -> list[VectorSearchResult]:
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
        .order_by(distance)
        .limit(top_k)
    )
    rows = (await session.execute(statement)).all()
    results: list[VectorSearchResult] = []
    for chunk, version, document, raw_distance in rows:
        score = max(0.0, min(1.0, 1.0 - float(raw_distance)))
        results.append(
            VectorSearchResult(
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
            )
        )
    return results

