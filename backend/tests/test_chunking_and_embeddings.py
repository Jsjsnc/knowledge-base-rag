import json
import math

import httpx
import pytest

from app.core.config import Settings
from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.exceptions import EmbeddingProviderError
from app.ingestion.parsers import SourceSpan
from app.rag.embeddings import (
    LocalHashEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
    create_embedding_provider,
)


def test_chunker_preserves_offsets_overlap_and_source_location() -> None:
    first = "第一部分。" + "报销需要有效发票。" * 12
    second = "第二部分。" + "住宿费用不得超过制度标准。" * 12
    text = f"{first}\n\n{second}"
    spans = (
        SourceSpan(0, len(first), 1, ("报销要求",)),
        SourceSpan(len(first) + 2, len(text), 2, ("住宿标准",)),
    )

    chunks = BoundaryAwareChunker(chunk_size=120, overlap=20).split(text, spans)

    assert len(chunks) >= 3
    assert all(chunk.content == text[chunk.start_char : chunk.end_char] for chunk in chunks)
    assert all(chunk.character_count <= 120 for chunk in chunks)
    assert chunks[1].start_char < chunks[0].end_char
    assert chunks[0].page_start == 1
    assert chunks[-1].page_end == 2
    assert chunks[0].heading_path == ("报销要求",)


@pytest.mark.asyncio
async def test_local_hash_embedding_is_deterministic_and_lexically_useful() -> None:
    provider = LocalHashEmbeddingProvider(dimension=1024)
    query = await provider.embed_query("报销发票")
    related = (await provider.embed_documents(["员工报销必须提供有效发票"]))[0]
    unrelated = (await provider.embed_documents(["今天的天气晴朗适合散步"]))[0]

    assert query == await provider.embed_query("报销发票")
    assert len(query) == 1024
    assert _cosine(query, related) > _cosine(query, unrelated)


def test_provider_rejects_dimension_that_does_not_match_database() -> None:
    settings = Settings(embedding_dimension=384)

    with pytest.raises(EmbeddingProviderError):
        create_embedding_provider(settings)


@pytest.mark.asyncio
async def test_openai_compatible_provider_contract() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://embedding.example/v1/embeddings"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 1.0, 0.0]},
                    {"index": 0, "embedding": [1.0, 0.0, 0.0]},
                ]
            },
        )

    provider = OpenAICompatibleEmbeddingProvider(
        base_url="https://embedding.example/v1",
        api_key="test-key",
        model="test-model",
        dimension=3,
        timeout_seconds=5,
        transport=httpx.MockTransport(handler),
    )

    vectors = await provider.embed_documents(["first", "second"])

    assert vectors == [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]


@pytest.mark.asyncio
async def test_openai_compatible_provider_batches_documents_and_preserves_order() -> None:
    requests: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        inputs = payload["input"]
        requests.append(inputs)
        data = [
            {
                "index": index,
                "embedding": [float(text.removeprefix("item-")), 1.0, 0.0],
            }
            for index, text in enumerate(inputs)
        ]
        return httpx.Response(200, json={"data": list(reversed(data))})

    provider = OpenAICompatibleEmbeddingProvider(
        base_url="https://embedding.example/v1",
        api_key="test-key",
        model="test-model",
        dimension=3,
        timeout_seconds=5,
        batch_size=10,
        transport=httpx.MockTransport(handler),
    )

    vectors = await provider.embed_documents([f"item-{index}" for index in range(25)])

    assert [len(batch) for batch in requests] == [10, 10, 5]
    assert [int(vector[0]) for vector in vectors] == list(range(25))


@pytest.mark.asyncio
async def test_openai_compatible_provider_exposes_safe_http_error_detail() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"error": {"message": "input array exceeds the service limit"}},
            request=request,
        )

    provider = OpenAICompatibleEmbeddingProvider(
        base_url="https://embedding.example/v1",
        api_key="test-key",
        model="test-model",
        dimension=3,
        timeout_seconds=5,
        batch_size=10,
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(EmbeddingProviderError, match=r"HTTP 400.*input array exceeds"):
        await provider.embed_documents(["first"])


def _cosine(left: list[float], right: list[float]) -> float:
    dot_product = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return dot_product / (left_norm * right_norm)
