from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.access import KnowledgeBaseMember, KnowledgeBaseRole
from app.models.knowledge_base import KnowledgeBase
from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseUpdate


async def create_knowledge_base(
    session: AsyncSession,
    data: KnowledgeBaseCreate,
    *,
    owner_user_id: UUID,
) -> KnowledgeBase:
    knowledge_base = KnowledgeBase.from_create(data)
    session.add(knowledge_base)
    await session.flush()
    session.add(
        KnowledgeBaseMember(
            knowledge_base_id=knowledge_base.id,
            user_id=owner_user_id,
            role=KnowledgeBaseRole.OWNER,
        )
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise
    await session.refresh(knowledge_base)
    return knowledge_base


async def list_knowledge_bases(
    session: AsyncSession,
    *,
    user_id: UUID,
    offset: int,
    limit: int,
) -> list[KnowledgeBase]:
    statement = (
        select(KnowledgeBase)
        .join(
            KnowledgeBaseMember,
            KnowledgeBaseMember.knowledge_base_id == KnowledgeBase.id,
        )
        .where(KnowledgeBaseMember.user_id == user_id)
        .order_by(KnowledgeBase.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    result = await session.scalars(statement)
    return list(result.all())


async def get_knowledge_base(
    session: AsyncSession,
    knowledge_base_id: UUID,
) -> KnowledgeBase | None:
    return await session.get(KnowledgeBase, knowledge_base_id)


async def update_knowledge_base(
    session: AsyncSession,
    knowledge_base: KnowledgeBase,
    data: KnowledgeBaseUpdate,
) -> KnowledgeBase:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(knowledge_base, field, value)

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise
    await session.refresh(knowledge_base)
    return knowledge_base


async def delete_knowledge_base(
    session: AsyncSession,
    knowledge_base: KnowledgeBase,
) -> None:
    await session.delete(knowledge_base)
    await session.commit()
