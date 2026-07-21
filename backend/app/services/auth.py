import asyncio
from typing import cast
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models.access import User


async def create_user(
    session: AsyncSession,
    *,
    username: str,
    password: str,
) -> User:
    user = User(
        username=username.lower(),
        password_hash=await asyncio.to_thread(hash_password, password),
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise
    await session.refresh(user)
    return user


async def authenticate_user(
    session: AsyncSession,
    *,
    username: str,
    password: str,
) -> User | None:
    user = await get_user_by_username(session, username)
    if user is None or not user.is_active:
        return None
    valid = await asyncio.to_thread(verify_password, password, user.password_hash)
    return user if valid else None


async def get_user(session: AsyncSession, user_id: UUID) -> User | None:
    return await session.get(User, user_id)


async def get_user_by_username(session: AsyncSession, username: str) -> User | None:
    return cast(
        User | None,
        await session.scalar(
            select(User).where(User.username == username.strip().lower())
        ),
    )
