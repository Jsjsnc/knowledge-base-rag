import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from typing import Protocol
from uuid import UUID, uuid4

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import Headers

from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import (
    EmbeddingProviderError,
    IndexingError,
    IngestionError,
    TaskQueueError,
)
from app.ingestion.parsers import parse_document
from app.ingestion.storage import FileStorage
from app.ingestion.web import WebPageFetcher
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


@dataclass(frozen=True, slots=True)
class DocumentSummary:
    document: Document
    latest_version: DocumentVersion | None
    ingestion_job: IngestionJob | None


class CacheVersionBumper(Protocol):
    """Small protocol-like base used to avoid coupling ingestion to Redis."""

    async def bump_version(self, knowledge_base_id: UUID) -> int | None: ...


async def ingest_document(
    session: AsyncSession,
    *,
    knowledge_base: KnowledgeBase,
    upload: UploadFile,
    storage: FileStorage,
    chunker: BoundaryAwareChunker | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    process_immediately: bool = True,
    cache_version_bumper: CacheVersionBumper | None = None,
    source_url: str | None = None,
    source_fetched_at: datetime | None = None,
) -> IngestionResult:
    """Persist an immutable upload and optionally process it in the request."""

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
        content_type=stored.content_type[:255],
        file_extension=stored.extension,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        source_url=source_url,
        source_fetched_at=source_fetched_at,
    )
    job = IngestionJob(
        id=uuid4(),
        document_version_id=version_id,
        status=IngestionStatus.PENDING,
        stage="QUEUED",
        progress_percent=0,
    )
    session.add_all([document, version, job])
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        storage.remove(stored.relative_path)
        raise

    if process_immediately:
        if chunker is None or embedding_provider is None:
            raise ValueError("Immediate ingestion requires chunker and embedding provider")
        try:
            await process_ingestion_job(
                session,
                job_id=job.id,
                storage=storage,
                chunker=chunker,
                embedding_provider=embedding_provider,
                cache_version_bumper=cache_version_bumper,
            )
        except Exception as error:
            await mark_ingestion_failure(
                session,
                job_id=job.id,
                error=error,
                will_retry=False,
            )

    return await _load_ingestion_result(session, job.id)


async def process_ingestion_job(
    session: AsyncSession,
    *,
    job_id: UUID,
    storage: FileStorage,
    chunker: BoundaryAwareChunker,
    embedding_provider: EmbeddingProvider,
    cache_version_bumper: CacheVersionBumper | None = None,
) -> IngestionResult:
    """Parse and index one queued job; safe redelivery returns the completed result."""

    locked_job = await session.scalar(
        select(IngestionJob).where(IngestionJob.id == job_id).with_for_update()
    )
    if locked_job is None:
        raise LookupError("Ingestion job not found")
    result = await _load_ingestion_result(session, job_id)
    job = result.job
    document = result.document
    version = result.version

    if job.status is IngestionStatus.COMPLETED:
        await session.commit()
        return result
    if job.status is IngestionStatus.RUNNING:
        await session.commit()
        return result

    job.status = IngestionStatus.RUNNING
    job.stage = "PARSING"
    job.progress_percent = 10
    job.attempt_count += 1
    job.retryable = False
    job.error_code = None
    job.error_message = None
    job.started_at = datetime.now(UTC)
    job.completed_at = None
    document.status = DocumentStatus.PROCESSING
    await session.commit()

    try:
        parsed = await asyncio.to_thread(
            parse_document,
            storage.resolve(version.storage_path),
            version.file_extension,
            version.content_type,
        )
        version.extracted_text = parsed.text
        version.parser_name = parsed.parser_name
        version.page_count = parsed.page_count
        version.character_count = parsed.character_count
        version.source_map = [span.to_dict() for span in parsed.source_spans]
        job.stage = "INDEXING"
        job.progress_percent = 40
        await session.commit()

        await index_document_version(
            session,
            version=version,
            parsed=parsed,
            chunker=chunker,
            embedding_provider=embedding_provider,
        )
        knowledge_base = await session.get(KnowledgeBase, document.knowledge_base_id)
        if knowledge_base is None:
            raise IndexingError("Knowledge base was deleted during ingestion")
        knowledge_base.embedding_model = embedding_provider.model_name
        knowledge_base.embedding_dimension = embedding_provider.dimension
        document.status = DocumentStatus.READY
        job.status = IngestionStatus.COMPLETED
        job.stage = "COMPLETED"
        job.progress_percent = 100
        job.retryable = False
        job.completed_at = datetime.now(UTC)
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    if cache_version_bumper is not None:
        await cache_version_bumper.bump_version(document.knowledge_base_id)
    return await _load_ingestion_result(session, job_id)


async def mark_ingestion_failure(
    session: AsyncSession,
    *,
    job_id: UUID,
    error: Exception,
    will_retry: bool,
) -> IngestionJob:
    """Persist retry or terminal failure state after a processing exception."""

    await session.rollback()
    result = await _load_ingestion_result(session, job_id)
    retryable_error = isinstance(
        error,
        (EmbeddingProviderError, IndexingError, TaskQueueError),
    )
    result.job.error_code = (
        error.code if isinstance(error, IngestionError) else "UNEXPECTED_INGESTION_ERROR"
    )
    result.job.error_message = str(error)[:1000]
    result.job.retryable = retryable_error
    if will_retry and retryable_error:
        result.job.status = IngestionStatus.PENDING
        result.job.stage = "RETRYING"
        result.job.completed_at = None
        result.document.status = DocumentStatus.PROCESSING
    else:
        result.job.status = IngestionStatus.FAILED
        result.job.stage = "FAILED"
        result.job.completed_at = datetime.now(UTC)
        result.document.status = DocumentStatus.FAILED
    await session.commit()
    await session.refresh(result.job)
    return result.job


async def prepare_ingestion_retry(
    session: AsyncSession,
    *,
    job_id: UUID,
) -> IngestionJob | None:
    job = await session.get(IngestionJob, job_id)
    if job is None:
        return None
    job.status = IngestionStatus.PENDING
    job.stage = "QUEUED"
    job.progress_percent = 0
    job.retryable = False
    job.error_code = None
    job.error_message = None
    job.completed_at = None
    version = await session.get(DocumentVersion, job.document_version_id)
    if version is not None:
        document = await session.get(Document, version.document_id)
        if document is not None:
            document.status = DocumentStatus.UPLOADED
    await session.commit()
    await session.refresh(job)
    return job


async def set_ingestion_task_id(
    session: AsyncSession,
    *,
    job_id: UUID,
    task_id: str,
) -> IngestionJob:
    job = await session.get(IngestionJob, job_id)
    if job is None:
        raise LookupError("Ingestion job not found")
    job.celery_task_id = task_id
    await session.commit()
    await session.refresh(job)
    return job


async def ingest_web_page(
    session: AsyncSession,
    *,
    knowledge_base: KnowledgeBase,
    url: str,
    fetcher: WebPageFetcher,
    storage: FileStorage,
    chunker: BoundaryAwareChunker | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    process_immediately: bool = True,
    cache_version_bumper: CacheVersionBumper | None = None,
) -> IngestionResult:
    fetched = await fetcher.fetch(url)
    upload = UploadFile(
        file=BytesIO(fetched.content),
        filename=fetched.filename,
        headers=Headers({"content-type": fetched.content_type}),
    )
    return await ingest_document(
        session,
        knowledge_base=knowledge_base,
        upload=upload,
        storage=storage,
        chunker=chunker,
        embedding_provider=embedding_provider,
        process_immediately=process_immediately,
        cache_version_bumper=cache_version_bumper,
        source_url=fetched.final_url,
        source_fetched_at=fetched.fetched_at,
    )


async def list_documents(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    document_ids: frozenset[UUID] | None,
    offset: int,
    limit: int,
) -> list[Document]:
    statement = select(Document).where(Document.knowledge_base_id == knowledge_base_id)
    if document_ids is not None:
        if not document_ids:
            return []
        statement = statement.where(Document.id.in_(document_ids))
    statement = (
        statement
        .order_by(Document.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    result = await session.scalars(statement)
    return list(result.all())


async def list_document_summaries(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    document_ids: frozenset[UUID] | None,
    offset: int,
    limit: int,
) -> list[DocumentSummary]:
    """Load one page of documents with their latest version and ingestion job."""

    documents = await list_documents(
        session,
        knowledge_base_id=knowledge_base_id,
        document_ids=document_ids,
        offset=offset,
        limit=limit,
    )
    if not documents:
        return []

    versions_result = await session.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id.in_(document.id for document in documents))
        .order_by(DocumentVersion.document_id, DocumentVersion.version_number.desc())
    )
    latest_versions: dict[UUID, DocumentVersion] = {}
    for version in versions_result.all():
        latest_versions.setdefault(version.document_id, version)

    version_ids = [version.id for version in latest_versions.values()]
    jobs_by_version_id: dict[UUID, IngestionJob] = {}
    if version_ids:
        jobs_result = await session.scalars(
            select(IngestionJob).where(IngestionJob.document_version_id.in_(version_ids))
        )
        jobs_by_version_id = {
            job.document_version_id: job for job in jobs_result.all()
        }

    summaries: list[DocumentSummary] = []
    for document in documents:
        latest_version = latest_versions.get(document.id)
        summaries.append(
            DocumentSummary(
                document=document,
                latest_version=latest_version,
                ingestion_job=(
                    jobs_by_version_id.get(latest_version.id)
                    if latest_version
                    else None
                ),
            )
        )
    return summaries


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


async def _load_ingestion_result(session: AsyncSession, job_id: UUID) -> IngestionResult:
    job = await session.get(IngestionJob, job_id)
    if job is None:
        raise LookupError("Ingestion job not found")
    version = await session.get(DocumentVersion, job.document_version_id)
    if version is None:
        raise LookupError("Document version not found")
    document = await session.get(Document, version.document_id)
    if document is None:
        raise LookupError("Document not found")
    await session.refresh(document)
    await session.refresh(version)
    await session.refresh(job)
    return IngestionResult(document=document, version=version, job=job)
