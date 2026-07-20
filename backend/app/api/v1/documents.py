from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.session import get_db_session
from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import (
    EmbeddingProviderError,
    FileTooLargeError,
    InvalidFileContentError,
    UnsupportedFileTypeError,
)
from app.ingestion.storage import FileStorage
from app.models.document import Document
from app.rag.embeddings import create_embedding_provider
from app.schemas.document import (
    DocumentContentResponse,
    DocumentDetailResponse,
    DocumentRead,
    DocumentUploadResponse,
    DocumentVersionRead,
    IngestionJobRead,
)
from app.services import document as document_service
from app.services import knowledge_base as knowledge_base_service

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
    session: DatabaseSession,
    file: Annotated[UploadFile, File(description="PDF、DOCX或Markdown文件")],
) -> DocumentUploadResponse:
    knowledge_base = await knowledge_base_service.get_knowledge_base(
        session,
        knowledge_base_id,
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    settings = get_settings()
    storage = FileStorage(settings.storage_root, settings.max_upload_size_mb)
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

    return DocumentUploadResponse(
        document=DocumentRead.model_validate(result.document),
        version=DocumentVersionRead.model_validate(result.version),
        ingestion_job=IngestionJobRead.model_validate(result.job),
    )


@router.get(
    "/knowledge-bases/{knowledge_base_id}/documents",
    response_model=list[DocumentRead],
    summary="查询知识库文档列表",
)
async def list_documents(
    knowledge_base_id: UUID,
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[Document]:
    knowledge_base = await knowledge_base_service.get_knowledge_base(
        session,
        knowledge_base_id,
    )
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return await document_service.list_documents(
        session,
        knowledge_base_id=knowledge_base_id,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/documents/{document_id}",
    response_model=DocumentDetailResponse,
    summary="查询文档及版本详情",
)
async def get_document(
    document_id: UUID,
    session: DatabaseSession,
) -> DocumentDetailResponse:
    document = await document_service.get_document(session, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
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
) -> DocumentContentResponse:
    version = await document_service.get_document_version(session, version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Document version not found")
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
) -> IngestionJobRead:
    job = await document_service.get_ingestion_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return IngestionJobRead.model_validate(job)
