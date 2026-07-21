import logging
from collections.abc import Awaitable
from typing import Literal, cast

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.config import get_settings

router = APIRouter()
logger = logging.getLogger(__name__)

CheckStatus = Literal["ok", "error"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class DependencyChecks(BaseModel):
    database: CheckStatus
    redis: CheckStatus


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: DependencyChecks


async def check_database(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        result = await connection.execute(text("SELECT 1"))
    return bool(result.scalar_one() == 1)


async def check_redis(client: Redis) -> bool:
    ping_result = cast(Awaitable[bool], client.ping())
    return bool(await ping_result)


@router.get("/health", response_model=HealthResponse, summary="检查后端服务状态")
async def health_check() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="检查后端依赖是否就绪",
)
async def readiness_check(
    request: Request,
    response: Response,
) -> ReadinessResponse:
    database_status: CheckStatus = "error"
    redis_status: CheckStatus = "error"

    try:
        if await check_database(request.app.state.db_engine):
            database_status = "ok"
    except Exception:
        logger.exception("Database readiness check failed")

    try:
        if await check_redis(request.app.state.redis):
            redis_status = "ok"
    except Exception:
        logger.exception("Redis readiness check failed")

    ready = database_status == "ok" and redis_status == "ok"
    if not ready:
        response.status_code = 503

    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        checks=DependencyChecks(
            database=database_status,
            redis=redis_status,
        ),
    )
