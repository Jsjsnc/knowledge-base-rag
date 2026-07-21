import json

import httpx
import pytest

from app.rag.exceptions import LLMProviderError
from app.rag.llms import LLMChatMessage, LocalDemoLLMProvider, OpenAICompatibleLLMProvider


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
                "choices": [{"message": {"content": "报销需要发票 [S1]。"}}],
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

    result = await provider.complete([LLMChatMessage(role="user", content="报销需要什么？")])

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
        async for chunk in provider.stream([LLMChatMessage(role="user", content="报销需要什么？")])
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
        async for _ in provider.stream([LLMChatMessage(role="user", content="question")]):
            pass


@pytest.mark.asyncio
async def test_local_demo_provider_extracts_cited_sentence_and_streams_same_answer() -> None:
    provider = LocalDemoLLMProvider()
    messages = [
        LLMChatMessage(role="system", content="只能依据参考资料回答。"),
        LLMChatMessage(
            role="user",
            content=(
                "参考资料：\n"
                "[S1] 文档=差旅制度.md；字符=0-100；检索分数=0.9000\n"
                "一线城市住宿标准上限为每人每天600元。其他城市上限为450元。\n"
                "<END SOURCE S1>\n\n"
                "当前问题：一线城市住宿标准是多少？"
            ),
        ),
    ]

    completion = await provider.complete(messages)
    chunks = [chunk async for chunk in provider.stream(messages)]

    assert completion.content == "一线城市住宿标准上限为每人每天600元。 [S1]"
    assert completion.total_tokens > 0
    assert "".join(chunk.delta for chunk in chunks) == completion.content
    assert chunks[-1].completion is not None
    assert chunks[-1].completion.content == completion.content


@pytest.mark.asyncio
async def test_local_demo_provider_keeps_current_question_for_offline_rewrite() -> None:
    provider = LocalDemoLLMProvider()
    completion = await provider.complete(
        [
            LLMChatMessage(role="system", content="你是检索查询改写器。"),
            LLMChatMessage(
                role="user",
                content="对话历史：\n用户：住宿标准是什么？\n\n当前问题：它需要谁审批？",
            ),
        ]
    )

    assert completion.content == "它需要谁审批？"


@pytest.mark.asyncio
async def test_local_demo_provider_normalizes_common_amount_expression() -> None:
    provider = LocalDemoLLMProvider()
    completion = await provider.complete(
        [
            LLMChatMessage(role="system", content="只能依据参考资料回答。"),
            LLMChatMessage(
                role="user",
                content=(
                    "参考资料：\n"
                    "[S1] 文档=制度.md；字符=0-100；检索分数=0.9000\n"
                    "单笔金额超过100元的费用必须提供合法有效的发票。"
                    "超过20000元时必须由总经理审批。\n"
                    "<END SOURCE S1>\n\n"
                    "当前问题：超过两万元的费用需要谁审批？"
                ),
            ),
        ]
    )

    assert completion.content == "超过20000元时必须由总经理审批。 [S1]"
