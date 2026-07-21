from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import AuthenticationError, decode_access_token
from app.db.session import get_db_session
from app.models.access import KnowledgeBaseRole, User
from app.models.document import Document
from app.services import access_control
from app.services import auth as auth_service
from app.services.access_control import KnowledgeBaseAccess

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = decode_access_token(token, get_settings())
    except AuthenticationError as error:
        raise credentials_error from error
    user = await auth_service.get_user(session, user_id)
    if user is None or not user.is_active:
        raise credentials_error
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def require_knowledge_base_access(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    user: User,
    roles: set[KnowledgeBaseRole] | None = None,
) -> KnowledgeBaseAccess:
    access = await access_control.get_knowledge_base_access(
        session,
        knowledge_base_id=knowledge_base_id,
        user_id=user.id,
    )
    if access is None:
        raise HTTPException(status_code=404, detail="Knowledge base not found")
    if roles is not None and access.membership.role not in roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient knowledge base permission",
        )
    return access


async def require_document_read_access(
    session: AsyncSession,
    *,
    document_id: UUID,
    user: User,
) -> tuple[Document, KnowledgeBaseAccess]:
    document = await session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    access = await access_control.get_knowledge_base_access(
        session,
        knowledge_base_id=document.knowledge_base_id,
        user_id=user.id,
    )
    if access is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if access.allowed_document_ids is not None and document.id not in access.allowed_document_ids:
        raise HTTPException(status_code=404, detail="Document not found")
    return document, access
