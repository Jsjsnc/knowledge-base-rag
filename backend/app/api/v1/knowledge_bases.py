import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import CurrentUser, require_knowledge_base_access
from app.core.config import get_settings
from app.db.session import get_db_session
from app.ingestion.storage import FileStorage
from app.models.access import KnowledgeBaseRole
from app.models.knowledge_base import KnowledgeBase
from app.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseRead,
    KnowledgeBaseUpdate,
)
from app.services import access_control
from app.services import knowledge_base as knowledge_base_service

router = APIRouter(prefix="/knowledge-bases")
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]
logger = logging.getLogger(__name__)


@router.post(
    "",
    response_model=KnowledgeBaseRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建知识库",
)
async def create_knowledge_base(
    data: KnowledgeBaseCreate,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> KnowledgeBase:
    try:
        return await knowledge_base_service.create_knowledge_base(
            session,
            data,
            owner_user_id=current_user.id,
        )
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Knowledge base name already exists",
        ) from error


@router.get("", response_model=list[KnowledgeBaseRead], summary="查询知识库列表")
async def list_knowledge_bases(
    session: DatabaseSession,
    current_user: CurrentUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[KnowledgeBase]:
    return await knowledge_base_service.list_knowledge_bases(
        session,
        user_id=current_user.id,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/{knowledge_base_id}",
    response_model=KnowledgeBaseRead,
    summary="查询知识库详情",
)
async def get_knowledge_base(
    knowledge_base_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> KnowledgeBase:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
    )
    return access.knowledge_base


@router.patch(
    "/{knowledge_base_id}",
    response_model=KnowledgeBaseRead,
    summary="更新知识库",
)
async def update_knowledge_base(
    knowledge_base_id: UUID,
    data: KnowledgeBaseUpdate,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> KnowledgeBase:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
        roles={KnowledgeBaseRole.OWNER, KnowledgeBaseRole.EDITOR},
    )
    try:
        return await knowledge_base_service.update_knowledge_base(
            session,
            access.knowledge_base,
            data,
        )
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Knowledge base name already exists",
        ) from error


@router.delete(
    "/{knowledge_base_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="删除知识库",
)
async def delete_knowledge_base(
    knowledge_base_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> Response:
    access = await require_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
        roles={KnowledgeBaseRole.OWNER},
    )
    await knowledge_base_service.delete_knowledge_base(session, access.knowledge_base)
    settings = get_settings()
    storage = FileStorage(settings.storage_root, settings.max_upload_size_mb)
    try:
        storage.remove_knowledge_base(knowledge_base_id)
    except OSError:
        logger.exception(
            "Failed to remove knowledge base storage directory",
            extra={"knowledge_base_id": str(knowledge_base_id)},
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{knowledge_base_id}/claim",
    response_model=KnowledgeBaseRead,
    summary="Claim a legacy knowledge base that has no members",
)
async def claim_legacy_knowledge_base(
    knowledge_base_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> KnowledgeBase:
    if not get_settings().allow_legacy_knowledge_base_claim:
        raise HTTPException(status_code=403, detail="Legacy knowledge base claim is disabled")
    try:
        knowledge_base = await access_control.claim_unowned_knowledge_base(
            session,
            knowledge_base_id=knowledge_base_id,
            user_id=current_user.id,
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if knowledge_base is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    return knowledge_base
