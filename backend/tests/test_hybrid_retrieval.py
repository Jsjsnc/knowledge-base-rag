import json
from uuid import UUID, uuid4

import httpx
import pytest

from app.rag.keyword import build_search_tokens, build_tsquery
from app.rag.rerankers import (
    DashScopeRerankProvider,
    LocalOverlapRerankProvider,
)
from app.services.retrieval import RetrievalResult, reciprocal_rank_fusion


def make_result(
    *,
    chunk_id: UUID,
    content: str,
    score: float,
    vector_rank: int | None = None,
    keyword_rank: int | None = None,
) -> RetrievalResult:
    return RetrievalResult(
        chunk_id=chunk_id,
        document_id=uuid4(),
        document_version_id=uuid4(),
        document_name="制度.md",
        score=score,
        content=content,
        start_char=0,
        end_char=len(content),
        page_start=None,
        page_end=None,
        heading_path=None,
        vector_score=score if vector_rank is not None else None,
        keyword_score=score if keyword_rank is not None else None,
        vector_rank=vector_rank,
        keyword_rank=keyword_rank,
    )


def test_keyword_tokenizer_preserves_numbers_english_and_chinese_bigrams() -> None:
    search_tokens = build_search_tokens("Invoice超过20000元时由总经理审批")
    query = build_tsquery("20000元由谁审批")

    assert "invoice" in search_tokens.split()
    assert "20000" in search_tokens.split()
    assert "总经" in search_tokens.split()
    assert "经理" in search_tokens.split()
    assert "20000" in query
    assert "审批" in query
    assert " | " in query


def test_rrf_rewards_candidates_found_by_both_retrievers() -> None:
    vector_only_id = uuid4()
    shared_id = uuid4()
    keyword_only_id = uuid4()
    vector_results = [
        make_result(
            chunk_id=vector_only_id,
            content="vector only",
            score=0.9,
            vector_rank=1,
        ),
        make_result(
            chunk_id=shared_id,
            content="shared",
            score=0.8,
            vector_rank=2,
        ),
    ]
    keyword_results = [
        make_result(
            chunk_id=shared_id,
            content="shared",
            score=0.7,
            keyword_rank=1,
        ),
        make_result(
            chunk_id=keyword_only_id,
            content="keyword only",
            score=0.6,
            keyword_rank=2,
        ),
    ]

    fused = reciprocal_rank_fusion(vector_results, keyword_results, rrf_k=60)

    assert fused[0].chunk_id == shared_id
    assert fused[0].vector_rank == 2
    assert fused[0].keyword_rank == 1
    assert fused[0].fusion_score is not None
    assert fused[0].fusion_score > float(fused[1].fusion_score or 0)


@pytest.mark.asyncio
async def test_local_reranker_reorders_candidates_without_external_calls() -> None:
    provider = LocalOverlapRerankProvider()

    result = await provider.rerank(
        query="超过20000元由谁审批",
        documents=[
            "员工报销需要提交有效发票。",
            "超过20000元的费用必须由总经理审批。",
        ],
        top_n=2,
    )

    assert result.scores[0].index == 1
    assert result.scores[0].score > result.scores[1].score


@pytest.mark.asyncio
async def test_dashscope_reranker_parses_scores_usage_and_request_id() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith(
            "/services/rerank/text-rerank/text-rerank"
        )
        assert request.headers["authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        assert payload["model"] == "gte-rerank-v2"
        assert payload["input"]["query"] == "审批规则"
        assert payload["parameters"]["top_n"] == 2
        return httpx.Response(
            200,
            headers={"x-request-id": "rerank-request-1"},
            json={
                "output": {
                    "results": [
                        {"index": 1, "relevance_score": 0.95},
                        {"index": 0, "relevance_score": 0.21},
                    ]
                },
                "usage": {"total_tokens": 36},
            },
        )

    provider = DashScopeRerankProvider(
        base_url="https://dashscope.example/api/v1",
        api_key="test-key",
        model="gte-rerank-v2",
        timeout_seconds=10,
        transport=httpx.MockTransport(handler),
    )

    result = await provider.rerank(
        query="审批规则",
        documents=["部门负责人审批", "总经理审批"],
        top_n=2,
    )

    assert [item.index for item in result.scores] == [1, 0]
    assert result.total_tokens == 36
    assert result.provider_request_id == "rerank-request-1"
