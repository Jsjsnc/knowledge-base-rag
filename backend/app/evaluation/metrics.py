import math
from collections.abc import Sequence

from app.evaluation.models import (
    ModeSummary,
    QuestionMetrics,
    QuestionRunResult,
)
from app.rag.retrieval import RetrievalMode


def calculate_question_metrics(
    matched_sources_by_rank: Sequence[set[int]],
    *,
    relevant_source_count: int,
    k_values: Sequence[int],
) -> QuestionMetrics:
    if relevant_source_count <= 0:
        raise ValueError("Retrieval metrics require at least one relevant source")
    hit_at_k: dict[str, bool] = {}
    recall_at_k: dict[str, float] = {}
    first_relevant_rank: int | None = None
    for rank, matches in enumerate(matched_sources_by_rank, start=1):
        if matches:
            first_relevant_rank = rank
            break
    for k in k_values:
        matched: set[int] = set()
        for result_matches in matched_sources_by_rank[:k]:
            matched.update(result_matches)
        hit_at_k[str(k)] = bool(matched)
        recall_at_k[str(k)] = round(
            min(1.0, len(matched) / relevant_source_count),
            8,
        )
    reciprocal_rank = (
        round(1 / first_relevant_rank, 8) if first_relevant_rank is not None else 0.0
    )
    return QuestionMetrics(
        hit_at_k=hit_at_k,
        recall_at_k=recall_at_k,
        reciprocal_rank=reciprocal_rank,
        first_relevant_rank=first_relevant_rank,
    )


def summarize_mode(
    mode: RetrievalMode,
    results: Sequence[QuestionRunResult],
    *,
    k_values: Sequence[int],
) -> ModeSummary:
    successful = [result for result in results if result.success]
    answerable = [result for result in results if result.answerable]
    hit_at_k = {
        str(k): _mean(
            [
                float(result.metrics.hit_at_k[str(k)])
                if result.metrics is not None
                else 0.0
                for result in answerable
            ]
        )
        for k in k_values
    }
    recall_at_k = {
        str(k): _mean(
            [
                result.metrics.recall_at_k[str(k)]
                if result.metrics is not None
                else 0.0
                for result in answerable
            ]
        )
        for k in k_values
    }
    latencies = [result.latency_ms for result in successful]
    return ModeSummary(
        mode=mode,
        question_count=len(results),
        answerable_count=len(answerable),
        successful_count=len(successful),
        success_rate=_mean([float(result.success) for result in results]),
        hit_at_k=hit_at_k,
        recall_at_k=recall_at_k,
        mrr=_mean(
            [
                result.metrics.reciprocal_rank
                if result.metrics is not None
                else 0.0
                for result in answerable
            ]
        ),
        average_latency_ms=round(_mean([float(value) for value in latencies]), 2),
        p95_latency_ms=_percentile_95(latencies),
        rerank_total_tokens=sum(result.rerank_total_tokens for result in successful),
    )


def _mean(values: Sequence[float]) -> float:
    if not values:
        return 0.0
    return round(sum(values) / len(values), 8)


def _percentile_95(values: Sequence[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return ordered[index]
