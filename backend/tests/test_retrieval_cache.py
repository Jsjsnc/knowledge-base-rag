from uuid import uuid4

import pytest

from app.rag.retrieval import RetrievalMode
from app.schemas.retrieval import VectorSearchResponse
from app.services.retrieval_cache import RetrievalCache, RetrievalCacheKey


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.values.get(key)

    async def setex(self, key: str, ttl: int, value: str) -> bool:
        assert ttl == 300
        self.values[key] = value
        return True

    async def incr(self, key: str) -> int:
        value = int(self.values.get(key, "0")) + 1
        self.values[key] = str(value)
        return value


def _response() -> VectorSearchResponse:
    return VectorSearchResponse(
        query="receipt policy",
        mode=RetrievalMode.HYBRID,
        embedding_model="local-hash-v1",
        vector_candidate_count=1,
        keyword_candidate_count=1,
        rerank_provider=None,
        rerank_model=None,
        rerank_total_tokens=0,
        rerank_latency_ms=None,
        rerank_request_id=None,
        results=[],
    )


@pytest.mark.asyncio
async def test_cache_hit_and_version_invalidation() -> None:
    fake = FakeRedis()
    cache = RetrievalCache(fake, enabled=True, ttl_seconds=300)  # type: ignore[arg-type]
    key = RetrievalCacheKey(
        knowledge_base_id=uuid4(),
        query="receipt policy",
        mode="hybrid",
        top_k=5,
        candidate_k=20,
        rrf_k=60,
        embedding_model="local-hash-v1",
        rerank_provider=None,
        rerank_model=None,
    )

    assert await cache.get(key) is None
    await cache.set(key, _response())
    cached = await cache.get(key)
    assert cached is not None
    assert cached.cache_hit is True

    assert await cache.bump_version(key.knowledge_base_id) == 1
    assert await cache.get(key) is None


class BrokenRedis(FakeRedis):
    async def get(self, key: str) -> str | None:
        raise OSError("redis unavailable")

    async def setex(self, key: str, ttl: int, value: str) -> bool:
        raise OSError("redis unavailable")

    async def incr(self, key: str) -> int:
        raise OSError("redis unavailable")


@pytest.mark.asyncio
async def test_cache_fails_open_when_redis_is_unavailable() -> None:
    cache = RetrievalCache(
        BrokenRedis(),  # type: ignore[arg-type]
        enabled=True,
        ttl_seconds=300,
    )
    key = RetrievalCacheKey(
        knowledge_base_id=uuid4(),
        query="policy",
        mode="keyword",
        top_k=5,
        candidate_k=20,
        rrf_k=60,
        embedding_model=None,
        rerank_provider=None,
        rerank_model=None,
    )

    assert await cache.get(key) is None
    await cache.set(key, _response())
    assert await cache.bump_version(key.knowledge_base_id) is None
