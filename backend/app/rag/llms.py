from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

from app.core.config import Settings
from app.rag.exceptions import LLMProviderError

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


class LLMProvider(Protocol):
    @property
    def provider_name(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def complete(self, messages: list[LLMChatMessage]) -> LLMCompletion: ...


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
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in messages
            ],
            "temperature": self.temperature,
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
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
            total_tokens = int(
                usage.get("total_tokens", input_tokens + output_tokens)
            )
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


def create_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "openai_compatible":
        return OpenAICompatibleLLMProvider(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
            temperature=settings.llm_temperature,
        )
    raise LLMProviderError(f"Unsupported LLM provider: {settings.llm_provider}")
