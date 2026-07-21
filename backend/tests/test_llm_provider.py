import json

import httpx
import pytest

from app.rag.exceptions import LLMProviderError
from app.rag.llms import LLMChatMessage, OpenAICompatibleLLMProvider


@pytest.mark.asyncio
async def test_openai_compatible_llm_provider_parses_completion_and_usage() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["model"] == "qwen-plus"
        assert payload["stream"] is False
        assert payload["messages"][0]["role"] == "user"
        return httpx.Response(
            200,
            headers={"x-request-id": "request-123"},
            json={
                "choices": [
                    {"message": {"content": "报销需要发票 [S1]。"}}
                ],
                "usage": {
                    "prompt_tokens": 101,
                    "completion_tokens": 19,
                    "total_tokens": 120,
                },
            },
        )

    provider = OpenAICompatibleLLMProvider(
        base_url="https://example.test/v1",
        api_key="test-key",
        model="qwen-plus",
        timeout_seconds=10,
        temperature=0.1,
        transport=httpx.MockTransport(handler),
    )

    result = await provider.complete(
        [LLMChatMessage(role="user", content="报销需要什么？")]
    )

    assert result.content == "报销需要发票 [S1]。"
    assert result.input_tokens == 101
    assert result.output_tokens == 19
    assert result.total_tokens == 120
    assert result.provider_request_id == "request-123"


@pytest.mark.asyncio
async def test_openai_compatible_llm_provider_hides_remote_error_body() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            500,
            json={"error": {"message": "remote internal details"}},
        )
    )
    provider = OpenAICompatibleLLMProvider(
        base_url="https://example.test/v1",
        api_key="test-key",
        model="qwen-plus",
        timeout_seconds=10,
        temperature=0.1,
        transport=transport,
    )

    with pytest.raises(LLMProviderError, match="LLM service request failed") as caught:
        await provider.complete([LLMChatMessage(role="user", content="question")])

    assert "remote internal details" not in str(caught.value)


@pytest.mark.asyncio
async def test_openai_compatible_llm_provider_streams_deltas_and_usage() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["stream"] is True
        assert payload["stream_options"] == {"include_usage": True}
        stream_body = "\n".join(
            [
                'data: {"id":"stream-123","choices":[{"delta":{"content":"报销"}}]}',
                'data: {"id":"stream-123","choices":[{"delta":{"content":"需要发票 [S1]。"}}]}',
                (
                    'data: {"id":"stream-123","choices":[],"usage":'
                    '{"prompt_tokens":80,"completion_tokens":12,"total_tokens":92}}'
                ),
                "data: [DONE]",
                "",
            ]
        )
        return httpx.Response(
            200,
            headers={
                "content-type": "text/event-stream",
                "x-request-id": "header-request-123",
            },
            content=stream_body.encode(),
        )

    provider = OpenAICompatibleLLMProvider(
        base_url="https://example.test/v1",
        api_key="test-key",
        model="qwen-plus",
        timeout_seconds=10,
        temperature=0.1,
        transport=httpx.MockTransport(handler),
    )

    chunks = [
        chunk
        async for chunk in provider.stream(
            [LLMChatMessage(role="user", content="报销需要什么？")]
        )
    ]

    assert [chunk.delta for chunk in chunks[:-1]] == ["报销", "需要发票 [S1]。"]
    assert chunks[-1].completion is not None
    assert chunks[-1].completion.content == "报销需要发票 [S1]。"
    assert chunks[-1].completion.total_tokens == 92
    assert chunks[-1].completion.provider_request_id == "header-request-123"


@pytest.mark.asyncio
async def test_openai_compatible_llm_provider_rejects_invalid_stream_event() -> None:
    provider = OpenAICompatibleLLMProvider(
        base_url="https://example.test/v1",
        api_key="test-key",
        model="qwen-plus",
        timeout_seconds=10,
        temperature=0.1,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=b"data: {not-json}\n\n",
            )
        ),
    )

    with pytest.raises(LLMProviderError, match="LLM streaming request failed"):
        async for _ in provider.stream(
            [LLMChatMessage(role="user", content="question")]
        ):
            pass
