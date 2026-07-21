from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import delete, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.access import (
    DocumentPermission,
    KnowledgeBaseMember,
    KnowledgeBaseRole,
    User,
)
from app.models.document import Document, DocumentVisibility
from app.models.knowledge_base import KnowledgeBase


@dataclass(frozen=True, slots=True)
class KnowledgeBaseAccess:
    knowledge_base: KnowledgeBase
    membership: KnowledgeBaseMember
    allowed_document_ids: frozenset[UUID] | None
    cache_scope: str

    @property
    def can_edit(self) -> bool:
        return self.membership.role in {
            KnowledgeBaseRole.OWNER,
            KnowledgeBaseRole.EDITOR,
        }

    @property
    def is_owner(self) -> bool:
        return self.membership.role is KnowledgeBaseRole.OWNER


@dataclass(frozen=True, slots=True)
class MemberRecord:
    membership: KnowledgeBaseMember
    user: User


async def get_knowledge_base_access(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    user_id: UUID,
) -> KnowledgeBaseAccess | None:
    knowledge_base = await session.get(KnowledgeBase, knowledge_base_id)
    if knowledge_base is None:
        return None
    membership = await session.get(
        KnowledgeBaseMember,
        {"knowledge_base_id": knowledge_base_id, "user_id": user_id},
    )
    if membership is None:
        return None
    if membership.role in {KnowledgeBaseRole.OWNER, KnowledgeBaseRole.EDITOR}:
        allowed_document_ids = None
    else:
        permission_exists = exists(
            select(DocumentPermission.document_id).where(
                DocumentPermission.document_id == Document.id,
                DocumentPermission.user_id == user_id,
            )
        )
        rows = await session.scalars(
            select(Document.id).where(
                Document.knowledge_base_id == knowledge_base_id,
                or_(
                    Document.visibility == DocumentVisibility.KNOWLEDGE_BASE,
                    permission_exists,
                ),
            )
        )
        allowed_document_ids = frozenset(rows.all())
    return KnowledgeBaseAccess(
        knowledge_base=knowledge_base,
        membership=membership,
        allowed_document_ids=allowed_document_ids,
        cache_scope=f"user:{user_id}",
    )


async def can_read_document(
    session: AsyncSession,
    *,
    document: Document,
    user_id: UUID,
) -> bool:
    access = await get_knowledge_base_access(
        session,
        knowledge_base_id=document.knowledge_base_id,
        user_id=user_id,
    )
    if access is None:
        return False
    return access.allowed_document_ids is None or document.id in access.allowed_document_ids


async def list_members(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
) -> list[MemberRecord]:
    rows = (
        await session.execute(
            select(KnowledgeBaseMember, User)
            .join(User, User.id == KnowledgeBaseMember.user_id)
            .where(KnowledgeBaseMember.knowledge_base_id == knowledge_base_id)
            .order_by(KnowledgeBaseMember.role, User.username)
        )
    ).all()
    return [MemberRecord(membership=membership, user=user) for membership, user in rows]


async def set_member(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    username: str,
    role: KnowledgeBaseRole,
) -> MemberRecord | None:
    user = await session.scalar(select(User).where(User.username == username.lower()))
    if user is None or not user.is_active:
        return None
    membership = await session.get(
        KnowledgeBaseMember,
        {"knowledge_base_id": knowledge_base_id, "user_id": user.id},
    )
    if membership is None:
        membership = KnowledgeBaseMember(
            knowledge_base_id=knowledge_base_id,
            user_id=user.id,
            role=role,
        )
        session.add(membership)
    else:
        if (
            membership.role is KnowledgeBaseRole.OWNER
            and role is not KnowledgeBaseRole.OWNER
        ):
            owner_count = await session.scalar(
                select(func.count())
                .select_from(KnowledgeBaseMember)
                .where(
                    KnowledgeBaseMember.knowledge_base_id == knowledge_base_id,
                    KnowledgeBaseMember.role == KnowledgeBaseRole.OWNER,
                )
            )
            if int(owner_count or 0) <= 1:
                raise ValueError("The last owner cannot be demoted")
        membership.role = role
    await session.commit()
    await session.refresh(membership)
    return MemberRecord(membership=membership, user=user)


async def remove_member(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    user_id: UUID,
) -> bool:
    membership = await session.get(
        KnowledgeBaseMember,
        {"knowledge_base_id": knowledge_base_id, "user_id": user_id},
    )
    if membership is None:
        return False
    if membership.role is KnowledgeBaseRole.OWNER:
        owner_count = await session.scalar(
            select(func.count())
            .select_from(KnowledgeBaseMember)
            .where(
                KnowledgeBaseMember.knowledge_base_id == knowledge_base_id,
                KnowledgeBaseMember.role == KnowledgeBaseRole.OWNER,
            )
        )
        if int(owner_count or 0) <= 1:
            raise ValueError("The last owner cannot be removed")
    document_ids = select(Document.id).where(
        Document.knowledge_base_id == knowledge_base_id
    )
    await session.execute(
        delete(DocumentPermission).where(
            DocumentPermission.user_id == user_id,
            DocumentPermission.document_id.in_(document_ids),
        )
    )
    await session.delete(membership)
    await session.commit()
    return True


async def replace_document_access(
    session: AsyncSession,
    *,
    document: Document,
    visibility: DocumentVisibility,
    allowed_usernames: list[str],
) -> list[MemberRecord]:
    records: list[MemberRecord] = []
    if allowed_usernames:
        rows = (
            await session.execute(
                select(KnowledgeBaseMember, User)
                .join(User, User.id == KnowledgeBaseMember.user_id)
                .where(
                    KnowledgeBaseMember.knowledge_base_id == document.knowledge_base_id,
                    User.username.in_(allowed_usernames),
                    User.is_active.is_(True),
                )
            )
        ).all()
        records = [MemberRecord(membership=membership, user=user) for membership, user in rows]
        found = {record.user.username for record in records}
        missing = sorted(set(allowed_usernames) - found)
        if missing:
            raise ValueError(
                "Users must be active knowledge base members: " + ", ".join(missing)
            )

    document.visibility = visibility
    await session.execute(
        delete(DocumentPermission).where(DocumentPermission.document_id == document.id)
    )
    if visibility is DocumentVisibility.RESTRICTED:
        session.add_all(
            DocumentPermission(document_id=document.id, user_id=record.user.id)
            for record in records
        )
    await session.commit()
    await session.refresh(document)
    return records if visibility is DocumentVisibility.RESTRICTED else []


async def get_document_grants(
    session: AsyncSession,
    *,
    document_id: UUID,
) -> list[MemberRecord]:
    rows = (
        await session.execute(
            select(KnowledgeBaseMember, User)
            .join(User, User.id == KnowledgeBaseMember.user_id)
            .join(
                DocumentPermission,
                (DocumentPermission.user_id == User.id)
                & (DocumentPermission.document_id == document_id),
            )
            .order_by(User.username)
        )
    ).all()
    return [MemberRecord(membership=membership, user=user) for membership, user in rows]


async def claim_unowned_knowledge_base(
    session: AsyncSession,
    *,
    knowledge_base_id: UUID,
    user_id: UUID,
) -> KnowledgeBase | None:
    knowledge_base = await session.scalar(
        select(KnowledgeBase)
        .where(KnowledgeBase.id == knowledge_base_id)
        .with_for_update()
    )
    if knowledge_base is None:
        return None
    member_count = await session.scalar(
        select(func.count())
        .select_from(KnowledgeBaseMember)
        .where(KnowledgeBaseMember.knowledge_base_id == knowledge_base_id)
    )
    if int(member_count or 0) > 0:
        raise ValueError("Knowledge base already has members")
    session.add(
        KnowledgeBaseMember(
            knowledge_base_id=knowledge_base_id,
            user_id=user_id,
            role=KnowledgeBaseRole.OWNER,
        )
    )
    await session.commit()
    await session.refresh(knowledge_base)
    return knowledge_base
