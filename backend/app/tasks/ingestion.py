import asyncio
from uuid import UUID

from celery import Task  # type: ignore[import-untyped]
from celery.result import AsyncResult  # type: ignore[import-untyped]
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import EmbeddingProviderError, IndexingError
from app.ingestion.storage import FileStorage
from app.rag.embeddings import create_embedding_provider
from app.services.document import mark_ingestion_failure, process_ingestion_job
from app.services.retrieval_cache import RetrievalCache
from app.tasks.celery_app import celery_app


@celery_app.task(bind=True, name="ingestion.process_document")  # type: ignore[untyped-decorator]
def process_document_task(task: Task, job_id: str) -> dict[str, str]:
    return asyncio.run(_process_document_task(task, UUID(job_id)))


async def _process_document_task(task: Task, job_id: UUID) -> dict[str, str]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        async with session_factory() as session:
            try:
                result = await process_ingestion_job(
                    session,
                    job_id=job_id,
                    storage=FileStorage(settings.storage_root, settings.max_upload_size_mb),
                    chunker=BoundaryAwareChunker(
                        settings.chunk_size,
                        settings.chunk_overlap,
                    ),
                    embedding_provider=create_embedding_provider(settings),
                    cache_version_bumper=RetrievalCache(
                        redis,
                        enabled=settings.retrieval_cache_enabled,
                        ttl_seconds=settings.retrieval_cache_ttl_seconds,
                    ),
                )
                return {"job_id": str(job_id), "status": result.job.status.value}
            except Exception as error:
                retryable = isinstance(error, (EmbeddingProviderError, IndexingError))
                retries = int(task.request.retries)
                will_retry = retryable and retries < settings.ingestion_max_retries
                await mark_ingestion_failure(
                    session,
                    job_id=job_id,
                    error=error,
                    will_retry=will_retry,
                )
                if will_retry:
                    countdown = settings.ingestion_retry_backoff_seconds * (2**retries)
                    raise task.retry(
                        exc=error,
                        countdown=countdown,
                        max_retries=settings.ingestion_max_retries,
                    ) from error
                return {"job_id": str(job_id), "status": "FAILED"}
    finally:
        await redis.aclose()
        await engine.dispose()


def enqueue_ingestion_job(job_id: UUID) -> str:
    result: AsyncResult = process_document_task.apply_async(args=[str(job_id)])
    return str(result.id)
