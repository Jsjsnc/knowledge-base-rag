from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    CurrentUser,
    require_document_read_access,
    require_knowledge_base_access,
)
from app.core.config import get_settings
from app.db.session import get_db_session
from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import (
    EmbeddingProviderError,
    FileTooLargeError,
    InvalidFileContentError,
    InvalidWebPageUrlError,
    TaskQueueError,
    UnsupportedFileTypeError,
    UnsupportedWebContentTypeError,
    WebPageFetchError,
)
from app.ingestion.storage import FileStorage
from app.ingestion.web import create_web_page_fetcher
from app.models.access import KnowledgeBaseRole
from app.rag.embeddings import create_embedding_provider
from app.schemas.document import (
    DocumentContentResponse,
    DocumentDetailResponse,
    DocumentListItemRead,
    DocumentRead,
    DocumentUploadResponse,
    DocumentVersionRead,
    IngestionJobRead,
    WebPageIngestRequest,
)
from app.services import document as document_service
from app.services.retrieval_cache import RetrievalCache
from app.tasks.ingestion import enqueue_ingestion_job

router = APIRouter()
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="上传并解析文档",
)
async def upload_document(
    knowledge_base_id: UUID,
    request: Request,
    session: DatabaseSession,
    current_user: CurrentUser,
    file: Annotated[
        UploadFile,
        File(description="PDF、DOCX、XLSX、HTML或Markdown文件"),
    ],
) -> DocumentUploadResponse:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
        roles={KnowledgeBaseRole.OWNER, KnowledgeBaseRole.EDITOR},
    )
    knowledge_base = access.knowledge_base

    settings = get_settings()
    storage = FileStorage(settings.storage_root, settings.max_upload_size_mb)
    chunker = None
    embedding_provider = None
    cache = RetrievalCache(
        request.app.state.redis,
        enabled=settings.retrieval_cache_enabled,
        ttl_seconds=settings.retrieval_cache_ttl_seconds,
    )
    if not settings.ingestion_async_enabled:
        try:
            chunker = BoundaryAwareChunker(settings.chunk_size, settings.chunk_overlap)
            embedding_provider = create_embedding_provider(settings)
        except (ValueError, EmbeddingProviderError) as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(error),
            ) from error
    try:
        result = await document_service.ingest_document(
            session,
            knowledge_base=knowledge_base,
            upload=file,
            storage=storage,
            chunker=chunker,
            embedding_provider=embedding_provider,
            process_immediately=not settings.ingestion_async_enabled,
            cache_version_bumper=cache,
        )
    except UnsupportedFileTypeError as error:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=str(error),
        ) from error
    except FileTooLargeError as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(error),
        ) from error
    except InvalidFileContentError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error

    if settings.ingestion_async_enabled:
        await _enqueue_or_raise(session, result.job.id)
        await session.refresh(result.job)

    return DocumentUploadResponse(
        document=DocumentRead.model_validate(result.document),
        version=DocumentVersionRead.model_validate(result.version),
        ingestion_job=IngestionJobRead.model_validate(result.job),
    )


@router.post(
    "/knowledge-bases/{knowledge_base_id}/web-pages",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="抓取并摄取公开静态网页",
)
async def ingest_web_page(
    knowledge_base_id: UUID,
    payload: WebPageIngestRequest,
    request: Request,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> DocumentUploadResponse:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
        roles={KnowledgeBaseRole.OWNER, KnowledgeBaseRole.EDITOR},
    )
    knowledge_base = access.knowledge_base

    settings = get_settings()
    storage = FileStorage(settings.storage_root, settings.max_upload_size_mb)
    chunker = None
    embedding_provider = None
    cache = RetrievalCache(
        request.app.state.redis,
        enabled=settings.retrieval_cache_enabled,
        ttl_seconds=settings.retrieval_cache_ttl_seconds,
    )
    try:
        fetcher = create_web_page_fetcher(settings)
        if not settings.ingestion_async_enabled:
            chunker = BoundaryAwareChunker(settings.chunk_size, settings.chunk_overlap)
            embedding_provider = create_embedding_provider(settings)
    except (ValueError, EmbeddingProviderError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    try:
        result = await document_service.ingest_web_page(
            session,
            knowledge_base=knowledge_base,
            url=payload.url,
            fetcher=fetcher,
            storage=storage,
            chunker=chunker,
            embedding_provider=embedding_provider,
            process_immediately=not settings.ingestion_async_enabled,
            cache_version_bumper=cache,
        )
    except InvalidWebPageUrlError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
    except FileTooLargeError as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(error),
        ) from error
    except UnsupportedWebContentTypeError as error:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=str(error),
        ) from error
    except WebPageFetchError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(error),
        ) from error
    except (UnsupportedFileTypeError, InvalidFileContentError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error

    if settings.ingestion_async_enabled:
        await _enqueue_or_raise(session, result.job.id)
        await session.refresh(result.job)

    return DocumentUploadResponse(
        document=DocumentRead.model_validate(result.document),
        version=DocumentVersionRead.model_validate(result.version),
        ingestion_job=IngestionJobRead.model_validate(result.job),
    )


@router.get(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=list[DocumentListItemRead],
    summary="查询知识库文档列表",
)
async def list_documents(
    knowledge_base_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[DocumentListItemRead]:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
    )
    summaries = await document_service.list_document_summaries(
        session,
        knowledge_base_id=knowledge_base_id,
        document_ids=access.allowed_document_ids,
        offset=offset,
        limit=limit,
    )
    return [
        DocumentListItemRead(
            **DocumentRead.model_validate(summary.document).model_dump(),
            latest_version=(
                DocumentVersionRead.model_validate(summary.latest_version)
                if summary.latest_version
                else None
            ),
            ingestion_job=(
                IngestionJobRead.model_validate(summary.ingestion_job)
                if summary.ingestion_job
                else None
            ),
        )
        for summary in summaries
    ]


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailResponse,
    summary="查询文档及版本详情",
)
async def get_document(
    document_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> DocumentDetailResponse:
    document, _ = await require_document_read_access(
        session,
        document_id=document_id,
        user=current_user,
    )
    versions = await document_service.list_document_versions(session, document_id)
    return DocumentDetailResponse(
        document=DocumentRead.model_validate(document),
        versions=[DocumentVersionRead.model_validate(version) for version in versions],
    )


@router.get(
    "/document-versions/{version_id}/content",
    response_model=DocumentContentResponse,
    summary="查看文档版本的解析文本",
)
async def get_document_content(
    version_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> DocumentContentResponse:
    version = await document_service.get_document_version(session, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Document version not found")
    await require_document_read_access(
        session,
        document_id=version.document_id,
        user=current_user,
    )
    if version.extracted_text is None or version.parser_name is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document content is not available",
        )
    return DocumentContentResponse(
        version_id=version.id,
        document_id=version.document_id,
        text=version.extracted_text,
        parser_name=version.parser_name,
        page_count=version.page_count,
        character_count=version.character_count or len(version.extracted_text),
    )


@router.get(
    "/ingestion-jobs/{job_id}",
    response_model=IngestionJobRead,
    summary="查询文档摄取任务状态",
)
async def get_ingestion_job(
    job_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> IngestionJobRead:
    job = await document_service.get_ingestion_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    version = await document_service.get_document_version(session, job.document_version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    await require_document_read_access(
        session,
        document_id=version.document_id,
        user=current_user,
    )
    return IngestionJobRead.model_validate(job)


@router.post(
    "/ingestion-jobs/{job_id}/retry",
    response_model=IngestionJobRead,
    summary="Retry a failed document ingestion job",
)
async def retry_ingestion_job(
    job_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> IngestionJobRead:
    job = await document_service.get_ingestion_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    version = await document_service.get_document_version(session, job.document_version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    _, access = await require_document_read_access(
        session,
        document_id=version.document_id,
        user=current_user,
    )
    if not access.can_edit:
        raise HTTPException(status_code=403, detail="Insufficient document permission")
    if job.status.value != "FAILED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed ingestion jobs can be retried",
        )
    await document_service.prepare_ingestion_retry(session, job_id=job_id)
    await _enqueue_or_raise(session, job_id)
    refreshed = await document_service.get_ingestion_job(session, job_id)
    if refreshed is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return IngestionJobRead.model_validate(refreshed)


async def _enqueue_or_raise(session: AsyncSession, job_id: UUID) -> None:
    try:
        task_id = enqueue_ingestion_job(job_id)
        await document_service.set_ingestion_task_id(
            session,
            job_id=job_id,
            task_id=task_id,
        )
    except Exception as error:
        queue_error = TaskQueueError("Background ingestion queue is unavailable")
        await document_service.mark_ingestion_failure(
            session,
            job_id=job_id,
            error=queue_error,
            will_retry=False,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": str(queue_error),
                "job_id": str(job_id),
            },
        ) from error
