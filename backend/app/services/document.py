import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import IngestionError
from app.ingestion.parsers import parse_document
from app.ingestion.storage import FileStorage
from app.models.document import (
    Document,
    DocumentStatus,
    DocumentVersion,
    IngestionJob,
    IngestionStatus,
)
from app.models.knowledge_base import KnowledgeBase
from app.rag.embeddings import EmbeddingProvider
from app.rag.indexing import index_document_version


@dataclass(frozen=True, slots=True)
class IngestionResult:
    document: Document
    version: DocumentVersion
    job: IngestionJob


async def ingest_document(
    session: AsyncSession,
    *,
    knowledge_base: KnowledgeBase,
    upload: UploadFile,
    storage: FileStorage,
    chunker: BoundaryAwareChunker,
    embedding_provider: EmbeddingProvider,
) -> IngestionResult:
    document_id = uuid4()
    version_id = uuid4()
    stored = await storage.save_upload(
        upload,
        knowledge_base_id=knowledge_base.id,
        document_id=document_id,
        version_number=1,
    )

    document = Document(
        id=document_id,
        knowledge_base_id=knowledge_base.id,
        display_name=stored.original_filename,
        status=DocumentStatus.UPLOADED,
    )
    version = DocumentVersion(
        id=version_id,
        document_id=document_id,
        version_number=1,
        original_filename=stored.original_filename,
        storage_path=stored.relative_path,
        content_type=stored.content_type,
        file_extension=stored.extension,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
    )
    job = IngestionJob(
        id=uuid4(),
        document_version_id=version_id,
        status=IngestionStatus.PENDING,
    )
    session.add_all([document, version, job])
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        storage.remove(stored.relative_path)
        raise

    document.status = DocumentStatus.PROCESSING
    job.status = IngestionStatus.RUNNING
    job.started_at = datetime.now(UTC)
    await session.commit()

    try:
        parsed = await asyncio.to_thread(
            parse_document,
            stored.absolute_path,
            stored.extension,
        )
        version.extracted_text = parsed.text
        version.parser_name = parsed.parser_name
        version.page_count = parsed.page_count
        version.character_count = parsed.character_count
        version.source_map = [span.to_dict() for span in parsed.source_spans]
        await index_document_version(
            session,
            version=version,
            parsed=parsed,
            chunker=chunker,
            embedding_provider=embedding_provider,
        )
        knowledge_base.embedding_model = embedding_provider.model_name
        knowledge_base.embedding_dimension = embedding_provider.dimension
        document.status = DocumentStatus.READY
        job.status = IngestionStatus.COMPLETED
    except IngestionError as error:
        document.status = DocumentStatus.FAILED
        job.status = IngestionStatus.FAILED
        job.error_code = error.code
        job.error_message = str(error)[:1000]
    except Exception as error:
        document.status = DocumentStatus.FAILED
        job.status = IngestionStatus.FAILED
        job.error_code = "UNEXPECTED_PARSE_ERROR"
        job.error_message = str(error)[:1000]
    finally:
        job.completed_at = datetime.now(UTC)
        await session.commit()

    await session.refresh(document)
    await session.refresh(version)
    await session.refresh(job)
    return IngestionResult(document=document, version=version, job=job)


async def list_documents(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    offset: int,
    limit: int,
) -> list[Document]:
    statement = (
        select(Document)
        .where(Document.knowledge_base_id == knowledge_base_id)
        .order_by(Document.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    result = await session.scalars(statement)
    return list(result.all())


async def get_document(session: AsyncSession, document_id: UUID) -> Document | None:
    return await session.get(Document, document_id)


async def list_document_versions(
    session: AsyncSession,
    document_id: UUID,
) -> list[DocumentVersion]:
    statement = (
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.version_number.desc())
    )
    result = await session.scalars(statement)
    return list(result.all())


async def get_document_version(
    session: AsyncSession,
    version_id: UUID,
) -> DocumentVersion | None:
    return await session.get(DocumentVersion, version_id)


async def get_ingestion_job(
    session: AsyncSession,
    job_id: UUID,
) -> IngestionJob | None:
    return await session.get(IngestionJob, job_id)
