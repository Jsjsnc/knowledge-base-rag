from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Create shared resources on startup and release them on shutdown."""

    settings = get_settings()

    app.state.db_engine = create_async_engine(
        settings.database_url,
        echo=settings.debug,
        pool_pre_ping=True,
    )
    app.state.db_session_factory = async_sessionmaker(
        app.state.db_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    app.state.redis = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
    )

    try:
        yield
    finally:
        await app.state.redis.aclose()
        await app.state.db_engine.dispose()
