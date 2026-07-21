import hashlib
import json
import logging
from dataclasses import asdict, dataclass
from uuid import UUID

from pydantic import ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.schemas.retrieval import VectorSearchResponse

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RetrievalCacheKey:
    knowledge_base_id: UUID
    query: str
    mode: str
    top_k: int
    candidate_k: int
    rrf_k: int
    embedding_model: str | None
    rerank_provider: str | None
    rerank_model: str | None
    permission_scope: str = "public"


class RetrievalCache:
    """Versioned Redis cache that fails open when Redis is unavailable."""

    def __init__(self, redis: Redis, *, enabled: bool, ttl_seconds: int) -> None:
        self.redis = redis
        self.enabled = enabled
        self.ttl_seconds = ttl_seconds

    async def get(self, key: RetrievalCacheKey) -> VectorSearchResponse | None:
        if not self.enabled:
            return None
        try:
            version = await self._get_version(key.knowledge_base_id)
            payload = await self.redis.get(self._result_key(key, version))
            if payload is None:
                return None
            response = VectorSearchResponse.model_validate_json(payload)
            return response.model_copy(update={"cache_hit": True})
        except (RedisError, OSError, ValidationError, ValueError, TypeError) as error:
            logger.warning("Retrieval cache read failed: %s", error)
            return None

    async def set(self, key: RetrievalCacheKey, response: VectorSearchResponse) -> None:
        if not self.enabled:
            return
        try:
            version = await self._get_version(key.knowledge_base_id)
            payload = response.model_copy(update={"cache_hit": False}).model_dump_json()
            await self.redis.setex(
                self._result_key(key, version),
                self.ttl_seconds,
                payload,
            )
        except (RedisError, OSError, ValueError, TypeError) as error:
            logger.warning("Retrieval cache write failed: %s", error)

    async def bump_version(self, knowledge_base_id: UUID) -> int | None:
        if not self.enabled:
            return None
        try:
            return int(await self.redis.incr(self._version_key(knowledge_base_id)))
        except (RedisError, OSError, ValueError, TypeError) as error:
            logger.warning("Retrieval cache invalidation failed: %s", error)
            return None

    async def _get_version(self, knowledge_base_id: UUID) -> int:
        value = await self.redis.get(self._version_key(knowledge_base_id))
        return int(value) if value is not None else 0

    @staticmethod
    def _version_key(knowledge_base_id: UUID) -> str:
        return f"rag:kb:{knowledge_base_id}:version"

    @staticmethod
    def _result_key(key: RetrievalCacheKey, version: int) -> str:
        canonical = asdict(key)
        canonical["knowledge_base_id"] = str(key.knowledge_base_id)
        canonical["query"] = key.query.strip()
        digest = hashlib.sha256(
            json.dumps(
                canonical,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
        return f"rag:search:{key.knowledge_base_id}:v{version}:{digest}"
