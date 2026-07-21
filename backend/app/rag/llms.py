import json
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

from app.core.config import Settings
from app.rag.exceptions import LLMProviderError
from app.rag.keyword import tokenize_for_keyword_search

LLMRole = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class LLMChatMessage:
    role: LLMRole
    content: str


@dataclass(frozen=True, slots=True)
class LLMCompletion:
    content: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    provider_request_id: str | None = None


@dataclass(frozen=True, slots=True)
class LLMStreamChunk:
    """One text delta or the final usage-bearing completion."""

    delta: str = ""
    completion: LLMCompletion | None = None


class LLMProvider(Protocol):
    @property
    def provider_name(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion: ...

    def stream(self, messages: list[LLMChatMessage]) -> AsyncIterator[LLMStreamChunk]: ...


class OpenAICompatibleLLMProvider:
    """Chat-completions adapter used by Bailian and other compatible providers."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        temperature: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not base_url or not model:
            raise LLMProviderError(
                "LLM base URL and model are required for openai_compatible provider"
            )
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._model_name = model
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature
        self.transport = transport

    @property
    def provider_name(self) -> str:
        return "openai_compatible"

    @property
    def model_name(self) -> str:
        return self._model_name

    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion:
        payload = self._payload(messages, stream=False)
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise LLMProviderError("LLM service request failed") from error

        try:
            content = body["choices"][0]["message"]["content"]
            usage = body.get("usage", {})
            input_tokens = int(usage.get("prompt_tokens", 0))
            output_tokens = int(usage.get("completion_tokens", 0))
            total_tokens = int(usage.get("total_tokens", input_tokens + output_tokens))
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise LLMProviderError("LLM service returned an invalid response") from error

        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError("LLM service returned an empty answer")
        request_id = response.headers.get("x-request-id") or body.get("id")
        if request_id is not None and not isinstance(request_id, str):
            request_id = str(request_id)
        return LLMCompletion(
            content=content.strip(),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            provider_request_id=request_id,
        )

    async def stream(
        self,
        messages: list[LLMChatMessage],
    ) -> AsyncIterator[LLMStreamChunk]:
        """Yield OpenAI-compatible SSE text deltas, then one final completion."""

        content_parts: list[str] = []
        input_tokens = 0
        output_tokens = 0
        total_tokens = 0
        request_id: str | None = None
        payload = self._payload(messages, stream=True)
        payload["stream_options"] = {"include_usage": True}
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                ) as response:
                    response.raise_for_status()
                    request_id = response.headers.get("x-request-id")
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw_data = line[5:].strip()
                        if not raw_data:
                            continue
                        if raw_data == "[DONE]":
                            break
                        body = json.loads(raw_data)
                        body_request_id = body.get("id")
                        if request_id is None and body_request_id is not None:
                            request_id = str(body_request_id)
                        usage = body.get("usage")
                        if isinstance(usage, dict):
                            input_tokens = int(usage.get("prompt_tokens", 0))
                            output_tokens = int(usage.get("completion_tokens", 0))
                            total_tokens = int(
                                usage.get(
                                    "total_tokens",
                                    input_tokens + output_tokens,
                                )
                            )
                        choices = body.get("choices", [])
                        if not choices:
                            continue
                        delta = choices[0].get("delta", {}).get("content")
                        if isinstance(delta, str) and delta:
                            content_parts.append(delta)
                            yield LLMStreamChunk(delta=delta)
        except (httpx.HTTPError, json.JSONDecodeError, TypeError, ValueError) as error:
            raise LLMProviderError("LLM streaming request failed") from error

        content = "".join(content_parts).strip()
        if not content:
            raise LLMProviderError("LLM service returned an empty streamed answer")
        yield LLMStreamChunk(
            completion=LLMCompletion(
                content=content,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                provider_request_id=request_id,
            )
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _payload(
        self,
        messages: list[LLMChatMessage],
        *,
        stream: bool,
    ) -> dict[str, object]:
        return {
            "model": self.model_name,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
            "temperature": self.temperature,
            "stream": stream,
        }


class LocalDemoLLMProvider:
    """Deterministic extractive provider for offline UI and integration checks.

    It is intentionally not a semantic model and must never be used for quality metrics.
    """

    source_pattern = re.compile(
        r"\[S(?P<index>\d+)\][^\n]*\n(?P<content>.*?)\n<END SOURCE S(?P=index)>",
        re.DOTALL,
    )
    sentence_pattern = re.compile(r"(?<=[。！？!?；;\n])")

    @property
    def provider_name(self) -> str:
        return "local_demo"

    @property
    def model_name(self) -> str:
        return "local-demo-v1"

    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion:
        content = self._generate(messages)
        return self._completion(messages, content)

    async def stream(
        self,
        messages: list[LLMChatMessage],
    ) -> AsyncIterator[LLMStreamChunk]:
        content = self._generate(messages)
        for start in range(0, len(content), 12):
            yield LLMStreamChunk(delta=content[start : start + 12])
        yield LLMStreamChunk(completion=self._completion(messages, content))

    def _generate(self, messages: list[LLMChatMessage]) -> str:
        if not messages:
            raise LLMProviderError("Local demo provider requires at least one message")
        if "检索查询改写器" in messages[0].content:
            return messages[-1].content.rsplit("当前问题：", 1)[-1].strip()

        prompt = messages[-1].content
        question = prompt.rsplit("当前问题：", 1)[-1].strip()
        sources = [
            (int(match.group("index")), match.group("content").strip())
            for match in self.source_pattern.finditer(prompt)
        ]
        if not sources:
            return "INSUFFICIENT_EVIDENCE"

        question_tokens = set(self._tokens(question))
        question_numbers = {token for token in question_tokens if token.isdigit()}
        candidates: list[tuple[float, int, int, int, str]] = []
        for source_index, source_content in sources:
            for raw_sentence in self.sentence_pattern.split(source_content):
                raw_sentence = raw_sentence.strip()
                if not raw_sentence or raw_sentence.startswith(("#", ">")):
                    continue
                sentence = raw_sentence.strip(" -*\t\r\n")
                if len(sentence) < 4:
                    continue
                sentence_tokens = set(self._tokens(sentence))
                overlap = len(question_tokens & sentence_tokens)
                number_overlap = len(question_numbers & sentence_tokens)
                weighted_overlap = overlap + number_overlap * 5
                coverage = weighted_overlap / max(1, len(question_tokens))
                candidates.append(
                    (
                        coverage,
                        number_overlap,
                        overlap,
                        -len(sentence),
                        f"{sentence} [S{source_index}]",
                    )
                )

        if not candidates:
            source_index, content = sources[0]
            excerpt = content[:180].strip()
            return f"{excerpt} [S{source_index}]" if excerpt else "INSUFFICIENT_EVIDENCE"
        return max(candidates, key=lambda item: item[:4])[4]

    def _completion(
        self,
        messages: list[LLMChatMessage],
        content: str,
    ) -> LLMCompletion:
        input_tokens = sum(
            max(1, len(self._tokens(message.content))) for message in messages
        )
        output_tokens = max(1, len(self._tokens(content)))
        return LLMCompletion(
            content=content,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            provider_request_id=None,
        )

    @staticmethod
    def _tokens(text: str) -> list[str]:
        normalized = (
            text.replace("两万元", "20000元")
            .replace("2万元", "20000元")
            .replace("两万", "20000")
        )
        return tokenize_for_keyword_search(normalized)


def create_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleLLMProvider(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
            temperature=settings.llm_temperature,
        )
    if settings.llm_provider == "local_demo":
        return LocalDemoLLMProvider()
    raise LLMProviderError(f"Unsupported LLM provider: {settings.llm_provider}")
