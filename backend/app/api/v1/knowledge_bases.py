from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models.knowledge_base import KnowledgeBase
from app.schemas.knowledge_base import (
    KnowledgeBaseCreate,
    KnowledgeBaseRead,
    KnowledgeBaseUpdate,
)
from app.services import knowledge_base as knowledge_base_service

router = APIRouter(prefix="/knowledge-bases")
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]


async def require_knowledge_base(
    session: AsyncSession,
    knowledge_base_id: UUID,
) -> KnowledgeBase:
    knowledge_base = await knowledge_base_service.get_knowledge_base(
        session,
        knowledge_base_id,
    )
    if knowledge_base is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge base not found",
        )
    return knowledge_base


@router.post(
    "",
    response_model=KnowledgeBaseRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建知识库",
)
async def create_knowledge_base(
    data: KnowledgeBaseCreate,
    session: DatabaseSession,
) -> KnowledgeBase:
    try:
        return await knowledge_base_service.create_knowledge_base(session, data)
    except IntegrityError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Knowledge base name already exists",
        ) from error


@router.get("", response_model=list[KnowledgeBaseRead], summary="查询知识库列表")
async def list_knowledge_bases(
    session: DatabaseSession,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[KnowledgeBase]:
    return await knowledge_base_service.list_knowledge_bases(
        session,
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
) -> KnowledgeBase:
    return await require_knowledge_base(session, knowledge_base_id)


@router.patch(
    "/{knowledge_base_id}",
    response_model=KnowledgeBaseRead,
    summary="更新知识库",
)
async def update_knowledge_base(
    knowledge_base_id: UUID,
    data: KnowledgeBaseUpdate,
    session: DatabaseSession,
) -> KnowledgeBase:
    knowledge_base = await require_knowledge_base(session, knowledge_base_id)
    try:
        return await knowledge_base_service.update_knowledge_base(
            session,
            knowledge_base,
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
) -> Response:
    knowledge_base = await require_knowledge_base(session, knowledge_base_id)
    await knowledge_base_service.delete_knowledge_base(session, knowledge_base)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
