from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import Settings
from app.rag.exceptions import RerankProviderError
from app.rag.keyword import tokenize_for_keyword_search


@dataclass(frozen=True, slots=True)
class RerankScore:
    index: int
    score: float


@dataclass(frozen=True, slots=True)
class RerankResponse:
    scores: tuple[RerankScore, ...]
    total_tokens: int = 0
    provider_request_id: str | None = None


class RerankProvider(Protocol):
    @property
    def provider_name(self) -> str: ...

    @property
    def model_name(self) -> str: ...

    async def rerank(
        self,
        *,
        query: str,
        documents: list[str],
        top_n: int,
    ) -> RerankResponse: ...


class LocalOverlapRerankProvider:
    """Deterministic lexical reranker for offline tests, not final evaluation."""

    @property
    def provider_name(self) -> str:
        return "local_overlap"

    @property
    def model_name(self) -> str:
        return "local-overlap-v1"

    async def rerank(
        self,
        *,
        query: str,
        documents: list[str],
        top_n: int,
    ) -> RerankResponse:
        query_terms = set(tokenize_for_keyword_search(query))
        scores: list[RerankScore] = []
        for index, document in enumerate(documents):
            document_terms = set(tokenize_for_keyword_search(document))
            intersection = query_terms & document_terms
            if not query_terms or not document_terms:
                score = 0.0
            else:
                coverage = len(intersection) / len(query_terms)
                union = query_terms | document_terms
                jaccard = len(intersection) / len(union)
                score = 0.8 * coverage + 0.2 * jaccard
            scores.append(RerankScore(index=index, score=round(score, 8)))
        scores.sort(key=lambda item: (-item.score, item.index))
        return RerankResponse(scores=tuple(scores[:top_n]))


class DashScopeRerankProvider:
    """Alibaba Cloud Model Studio text-rerank API adapter."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not base_url or not model:
            raise RerankProviderError(
                "Rerank base URL and model are required for dashscope provider"
            )
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._model_name = model
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    @property
    def provider_name(self) -> str:
        return "dashscope"

    @property
    def model_name(self) -> str:
        return self._model_name

    async def rerank(
        self,
        *,
        query: str,
        documents: list[str],
        top_n: int,
    ) -> RerankResponse:
        if not documents:
            return RerankResponse(scores=())
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload = {
            "model": self.model_name,
            "input": {"query": query, "documents": documents},
            "parameters": {
                "return_documents": False,
                "top_n": min(top_n, len(documents)),
            },
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
            ) as client:
                response = await client.post(
                    f"{self.base_url}/services/rerank/text-rerank/text-rerank",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                body = response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise RerankProviderError("Rerank service request failed") from error

        try:
            raw_results = body["output"]["results"]
            scores = tuple(
                RerankScore(
                    index=int(item["index"]),
                    score=float(item["relevance_score"]),
                )
                for item in raw_results
            )
            total_tokens = int(body.get("usage", {}).get("total_tokens", 0))
        except (KeyError, TypeError, ValueError) as error:
            raise RerankProviderError(
                "Rerank service returned an invalid response"
            ) from error
        _validate_scores(scores, document_count=len(documents))
        request_id = response.headers.get("x-request-id") or body.get("request_id")
        if request_id is not None and not isinstance(request_id, str):
            request_id = str(request_id)
        return RerankResponse(
            scores=scores,
            total_tokens=total_tokens,
            provider_request_id=request_id,
        )


def create_rerank_provider(settings: Settings) -> RerankProvider:
    if settings.rerank_provider == "local_overlap":
        return LocalOverlapRerankProvider()
    if settings.rerank_provider == "dashscope":
        return DashScopeRerankProvider(
            base_url=settings.rerank_base_url,
            api_key=settings.rerank_api_key,
            model=settings.rerank_model,
            timeout_seconds=settings.rerank_timeout_seconds,
        )
    raise RerankProviderError(
        f"Unsupported rerank provider: {settings.rerank_provider}"
    )


def _validate_scores(
    scores: tuple[RerankScore, ...],
    *,
    document_count: int,
) -> None:
    indices = [score.index for score in scores]
    if len(indices) != len(set(indices)):
        raise RerankProviderError("Rerank response contains duplicate indices")
    if any(index < 0 or index >= document_count for index in indices):
        raise RerankProviderError("Rerank response index is out of range")
    if any(score.score < 0 or score.score > 1 for score in scores):
        raise RerankProviderError("Rerank scores must be between 0 and 1")
