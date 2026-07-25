import hashlib
import math
import re
from typing import Protocol

import httpx

from app.core.config import Settings
from app.core.constants import EMBEDDING_DIMENSION
from app.ingestion.exceptions import EmbeddingProviderError

LATIN_TOKEN = re.compile(r"[a-z0-9]+")
CJK_SEQUENCE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]+")


class EmbeddingProvider(Protocol):
    @property
    def model_name(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    async def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


class LocalHashEmbeddingProvider:
    """Dependency-free lexical feature hashing for development, never final evaluation."""

    def __init__(self, dimension: int = EMBEDDING_DIMENSION) -> None:
        self._dimension = dimension

    @property
    def model_name(self) -> str:
        return "local-hash-v1"

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in self._tokens(text):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest, "big") % self.dimension
            vector[index] += 1.0
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]

    @staticmethod
    def _tokens(text: str) -> list[str]:
        lowered = text.lower()
        latin = [
            token[:-1] if token.endswith("s") and len(token) > 3 else token
            for token in LATIN_TOKEN.findall(lowered)
        ]
        cjk: list[str] = []
        for sequence in CJK_SEQUENCE.findall(text):
            cjk.extend(sequence)
            cjk.extend(sequence[index : index + 2] for index in range(len(sequence) - 1))
        return latin + cjk


class OpenAICompatibleEmbeddingProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        dimension: int,
        timeout_seconds: float,
        batch_size: int = 10,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not base_url or not model:
            raise EmbeddingProviderError(
                "Embedding base URL and model are required for openai_compatible provider"
            )
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._model_name = model
        self._dimension = dimension
        self.timeout_seconds = timeout_seconds
        self.batch_size = batch_size
        self.transport = transport

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = texts[start : start + self.batch_size]
            vectors.extend(await self._request(batch))
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self._request([text])
        return vectors[0]

    async def _request(self, texts: list[str]) -> list[list[float]]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "input": texts,
            "model": self.model_name,
            "dimensions": self.dimension,
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    f"{self.base_url}/embeddings",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except httpx.HTTPStatusError as error:
            detail = " ".join(error.response.text.split())[:500]
            suffix = f": {detail}" if detail else ""
            raise EmbeddingProviderError(
                f"Embedding service request failed (HTTP {error.response.status_code}){suffix}"
            ) from error
        except (httpx.HTTPError, ValueError) as error:
            raise EmbeddingProviderError("Embedding service request failed") from error

        try:
            ordered = sorted(body["data"], key=lambda item: item["index"])
            vectors = [list(map(float, item["embedding"])) for item in ordered]
        except (KeyError, TypeError, ValueError) as error:
            raise EmbeddingProviderError(
                "Embedding service returned an invalid response"
            ) from error
        self._validate(vectors, expected_count=len(texts))
        return vectors

    def _validate(self, vectors: list[list[float]], *, expected_count: int) -> None:
        if len(vectors) != expected_count:
            raise EmbeddingProviderError("Embedding response count does not match input count")
        if any(len(vector) != self.dimension for vector in vectors):
            raise EmbeddingProviderError(
                f"Embedding vectors must contain exactly {self.dimension} values"
            )


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_dimension != EMBEDDING_DIMENSION:
        raise EmbeddingProviderError(
            f"Configured dimension must match database dimension {EMBEDDING_DIMENSION}"
        )
    if settings.embedding_provider == "local_hash":
        return LocalHashEmbeddingProvider(settings.embedding_dimension)
    if settings.embedding_provider == "openai_compatible":
        return OpenAICompatibleEmbeddingProvider(
            base_url=settings.embedding_base_url,
            api_key=settings.embedding_api_key,
            model=settings.embedding_model,
            dimension=settings.embedding_dimension,
            timeout_seconds=settings.embedding_timeout_seconds,
            batch_size=settings.embedding_batch_size,
        )
    raise EmbeddingProviderError(f"Unsupported embedding provider: {settings.embedding_provider}")
