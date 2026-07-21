from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.access import User
from app.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseUpdate
from app.services.knowledge_base import (
    create_knowledge_base,
    delete_knowledge_base,
    get_knowledge_base,
    list_knowledge_bases,
    update_knowledge_base,
)


@pytest_asyncio.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as database_session:
        yield database_session

    await engine.dispose()


@pytest.mark.asyncio
async def test_knowledge_base_crud(session: AsyncSession) -> None:
    user = User(username="owner", password_hash="test-only")
    session.add(user)
    await session.commit()
    await session.refresh(user)
    created = await create_knowledge_base(
        session,
        KnowledgeBaseCreate(name="Finance Policies", description="Public finance policies"),
        owner_user_id=user.id,
    )
    assert created.id is not None
    assert created.name == "Finance Policies"

    listed = await list_knowledge_bases(session, user_id=user.id, offset=0, limit=20)
    assert [item.id for item in listed] == [created.id]

    loaded = await get_knowledge_base(session, created.id)
    assert loaded is not None

    updated = await update_knowledge_base(
        session,
        loaded,
        KnowledgeBaseUpdate(description="Updated description"),
    )
    assert updated.description == "Updated description"

    await delete_knowledge_base(session, updated)
    assert await get_knowledge_base(session, created.id) is None
