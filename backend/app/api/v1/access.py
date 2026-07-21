from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import CurrentUser, require_document_read_access
from app.api.dependencies import require_knowledge_base_access as require_kb_access
from app.core.config import get_settings
from app.db.session import get_db_session
from app.models.access import KnowledgeBaseRole
from app.schemas.access import (
    DocumentAccessRead,
    DocumentAccessUpdate,
    KnowledgeBaseMemberRead,
    KnowledgeBaseMemberUpsert,
)
from app.services import access_control
from app.services.retrieval_cache import RetrievalCache

router = APIRouter()
DatabaseSession = Annotated[AsyncSession, Depends(get_db_session)]
MANAGE_ROLES = {KnowledgeBaseRole.OWNER, KnowledgeBaseRole.EDITOR}


@router.get(
    "/knowledge-bases/{knowledge_base_id}/members",
    response_model=list[KnowledgeBaseMemberRead],
    summary="List knowledge base members",
)
async def list_knowledge_base_members(
    knowledge_base_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> list[KnowledgeBaseMemberRead]:
    await require_kb_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
        roles=MANAGE_ROLES,
    )
    records = await access_control.list_members(
        session,
        knowledge_base_id=knowledge_base_id,
    )
    return [_member_read(record) for record in records]


@router.put(
    "/knowledge-bases/{knowledge_base_id}/members",
    response_model=KnowledgeBaseMemberRead,
    summary="Add a member or update their role",
)
async def set_knowledge_base_member(
    knowledge_base_id: UUID,
    data: KnowledgeBaseMemberUpsert,
    request: Request,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> KnowledgeBaseMemberRead:
    await require_kb_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
        roles={KnowledgeBaseRole.OWNER},
    )
    try:
        record = await access_control.set_member(
            session,
            knowledge_base_id=knowledge_base_id,
            username=data.username,
            role=data.role,
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if record is None:
        raise HTTPException(status_code=404, detail="Active user not found")
    await _bump_access_version(request, knowledge_base_id)
    return _member_read(record)


@router.delete(
    "/knowledge-bases/{knowledge_base_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a knowledge base member",
)
async def remove_knowledge_base_member(
    knowledge_base_id: UUID,
    user_id: UUID,
    request: Request,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> Response:
    await require_kb_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user=current_user,
        roles={KnowledgeBaseRole.OWNER},
    )
    try:
        removed = await access_control.remove_member(
            session,
            knowledge_base_id=knowledge_base_id,
            user_id=user_id,
        )
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if not removed:
        raise HTTPException(status_code=404, detail="Knowledge base member not found")
    await _bump_access_version(request, knowledge_base_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/documents/{document_id}/access",
    response_model=DocumentAccessRead,
    summary="Get document visibility and explicit grants",
)
async def get_document_access(
    document_id: UUID,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> DocumentAccessRead:
    document, access = await require_document_read_access(
        session,
        document_id=document_id,
        user=current_user,
    )
    if not access.can_edit:
        raise HTTPException(status_code=403, detail="Insufficient document permission")
    records = await access_control.get_document_grants(session, document_id=document.id)
    return DocumentAccessRead(
        document_id=document.id,
        visibility=document.visibility,
        allowed_users=[_member_read(record) for record in records],
    )


@router.put(
    "/documents/{document_id}/access",
    response_model=DocumentAccessRead,
    summary="Replace document visibility and explicit read grants",
)
async def update_document_access(
    document_id: UUID,
    data: DocumentAccessUpdate,
    request: Request,
    session: DatabaseSession,
    current_user: CurrentUser,
) -> DocumentAccessRead:
    document, access = await require_document_read_access(
        session,
        document_id=document_id,
        user=current_user,
    )
    if not access.can_edit:
        raise HTTPException(status_code=403, detail="Insufficient document permission")
    try:
        records = await access_control.replace_document_access(
            session,
            document=document,
            visibility=data.visibility,
            allowed_usernames=data.allowed_usernames,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    await _bump_access_version(request, document.knowledge_base_id)
    return DocumentAccessRead(
        document_id=document.id,
        visibility=document.visibility,
        allowed_users=[_member_read(record) for record in records],
    )


def _member_read(record: access_control.MemberRecord) -> KnowledgeBaseMemberRead:
    return KnowledgeBaseMemberRead(
        user_id=record.user.id,
        username=record.user.username,
        role=record.membership.role,
        created_at=record.membership.created_at,
    )


async def _bump_access_version(request: Request, knowledge_base_id: UUID) -> None:
    settings = get_settings()
    cache = RetrievalCache(
        request.app.state.redis,
        enabled=settings.retrieval_cache_enabled,
        ttl_seconds=settings.retrieval_cache_ttl_seconds,
    )
    await cache.bump_version(knowledge_base_id)
