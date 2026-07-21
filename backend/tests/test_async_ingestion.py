from io import BytesIO
from pathlib import Path
from typing import cast

import pytest
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.datastructures import Headers

import app.models  # noqa: F401
from app.db.base import Base
from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import DocumentParseError, EmbeddingProviderError
from app.ingestion.storage import FileStorage
from app.models.document import IngestionStatus
from app.models.knowledge_base import KnowledgeBase
from app.rag.embeddings import LocalHashEmbeddingProvider
from app.services.document import (
    ingest_document,
    mark_ingestion_failure,
    process_ingestion_job,
)


async def _session_factory() -> tuple[
    async_sessionmaker[AsyncSession],
    object,
]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return (
        async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False),
        engine,
    )


def _markdown_upload(content: bytes = b"# Policy\n\nReceipts are required.") -> UploadFile:
    return UploadFile(
        file=BytesIO(content),
        filename="policy.md",
        headers=Headers({"content-type": "text/markdown"}),
    )


@pytest.mark.asyncio
async def test_queued_ingestion_tracks_progress_and_is_idempotent(tmp_path: Path) -> None:
    session_factory, raw_engine = await _session_factory()
    engine = cast(object, raw_engine)
    try:
        async with session_factory() as session:
            knowledge_base = KnowledgeBase(name="Async ingestion test")
            session.add(knowledge_base)
            await session.commit()
            await session.refresh(knowledge_base)

            created = await ingest_document(
                session,
                knowledge_base=knowledge_base,
                upload=_markdown_upload(),
                storage=FileStorage(tmp_path, 1),
                process_immediately=False,
            )
            assert created.job.status is IngestionStatus.PENDING
            assert created.job.stage == "QUEUED"
            assert created.job.progress_percent == 0

            completed = await process_ingestion_job(
                session,
                job_id=created.job.id,
                storage=FileStorage(tmp_path, 1),
                chunker=BoundaryAwareChunker(100, 10),
                embedding_provider=LocalHashEmbeddingProvider(),
            )
            assert completed.job.status is IngestionStatus.COMPLETED
            assert completed.job.stage == "COMPLETED"
            assert completed.job.progress_percent == 100
            assert completed.job.attempt_count == 1

            delivered_again = await process_ingestion_job(
                session,
                job_id=created.job.id,
                storage=FileStorage(tmp_path, 1),
                chunker=BoundaryAwareChunker(100, 10),
                embedding_provider=LocalHashEmbeddingProvider(),
            )
            assert delivered_again.job.attempt_count == 1
    finally:
        await engine.dispose()  # type: ignore[attr-defined]


class FailingEmbeddingProvider(LocalHashEmbeddingProvider):
    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise EmbeddingProviderError("temporary embedding outage")


@pytest.mark.asyncio
async def test_retryable_failure_has_limited_retry_state(tmp_path: Path) -> None:
    session_factory, raw_engine = await _session_factory()
    engine = cast(object, raw_engine)
    try:
        async with session_factory() as session:
            knowledge_base = KnowledgeBase(name="Retry ingestion test")
            session.add(knowledge_base)
            await session.commit()
            await session.refresh(knowledge_base)
            created = await ingest_document(
                session,
                knowledge_base=knowledge_base,
                upload=_markdown_upload(),
                storage=FileStorage(tmp_path, 1),
                process_immediately=False,
            )

            with pytest.raises(EmbeddingProviderError) as first_error:
                await process_ingestion_job(
                    session,
                    job_id=created.job.id,
                    storage=FileStorage(tmp_path, 1),
                    chunker=BoundaryAwareChunker(100, 10),
                    embedding_provider=FailingEmbeddingProvider(),
                )
            retrying = await mark_ingestion_failure(
                session,
                job_id=created.job.id,
                error=first_error.value,
                will_retry=True,
            )
            assert retrying.status is IngestionStatus.PENDING
            assert retrying.stage == "RETRYING"
            assert retrying.retryable is True

            with pytest.raises(EmbeddingProviderError) as final_error:
                await process_ingestion_job(
                    session,
                    job_id=created.job.id,
                    storage=FileStorage(tmp_path, 1),
                    chunker=BoundaryAwareChunker(100, 10),
                    embedding_provider=FailingEmbeddingProvider(),
                )
            failed = await mark_ingestion_failure(
                session,
                job_id=created.job.id,
                error=final_error.value,
                will_retry=False,
            )
            assert failed.status is IngestionStatus.FAILED
            assert failed.stage == "FAILED"
            assert failed.attempt_count == 2
            assert failed.retryable is True
    finally:
        await engine.dispose()  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_permanent_parse_error_is_not_retryable(tmp_path: Path) -> None:
    session_factory, raw_engine = await _session_factory()
    engine = cast(object, raw_engine)
    try:
        async with session_factory() as session:
            knowledge_base = KnowledgeBase(name="Permanent ingestion failure")
            session.add(knowledge_base)
            await session.commit()
            await session.refresh(knowledge_base)
            created = await ingest_document(
                session,
                knowledge_base=knowledge_base,
                upload=_markdown_upload(b"\xff\xfe\xfa"),
                storage=FileStorage(tmp_path, 1),
                process_immediately=False,
            )

            with pytest.raises(DocumentParseError) as parse_error:
                await process_ingestion_job(
                    session,
                    job_id=created.job.id,
                    storage=FileStorage(tmp_path, 1),
                    chunker=BoundaryAwareChunker(100, 10),
                    embedding_provider=LocalHashEmbeddingProvider(),
                )
            failed = await mark_ingestion_failure(
                session,
                job_id=created.job.id,
                error=parse_error.value,
                will_retry=False,
            )
            assert failed.status is IngestionStatus.FAILED
            assert failed.error_code == "DOCUMENT_PARSE_ERROR"
            assert failed.retryable is False
    finally:
        await engine.dispose()  # type: ignore[attr-defined]
