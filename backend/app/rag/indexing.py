from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import EmbeddingProviderError, IndexingError
from app.ingestion.parsers import ParsedDocument
from app.models.document import DocumentChunk, DocumentVersion
from app.rag.embeddings import EmbeddingProvider
from app.rag.keyword import build_search_tokens


async def index_document_version(
    session: AsyncSession,
    *,
    version: DocumentVersion,
    parsed: ParsedDocument,
    chunker: BoundaryAwareChunker,
    embedding_provider: EmbeddingProvider,
) -> list[DocumentChunk]:
    chunks = chunker.split(parsed.text, parsed.source_spans)
    if not chunks:
        raise IndexingError("Document did not produce any searchable chunks")

    vectors = await embedding_provider.embed_documents(
        [chunk.content for chunk in chunks]
    )
    if len(vectors) != len(chunks):
        raise EmbeddingProviderError("Embedding count does not match chunk count")
    if any(len(vector) != embedding_provider.dimension for vector in vectors):
        raise EmbeddingProviderError("Embedding dimension does not match provider configuration")

    await session.execute(
        delete(DocumentChunk).where(
            DocumentChunk.document_version_id == version.id
        )
    )
    records = [
        DocumentChunk(
            document_version_id=version.id,
            chunk_index=chunk.index,
            content=chunk.content,
            search_tokens=build_search_tokens(chunk.content),
            start_char=chunk.start_char,
            end_char=chunk.end_char,
            character_count=chunk.character_count,
            estimated_token_count=chunk.estimated_token_count,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            heading_path=list(chunk.heading_path) or None,
            embedding=vector,
            embedding_model=embedding_provider.model_name,
        )
        for chunk, vector in zip(chunks, vectors, strict=True)
    ]
    session.add_all(records)
    await session.flush()
    return records
