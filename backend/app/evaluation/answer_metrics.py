import math
from collections.abc import Sequence
from decimal import Decimal

from app.evaluation.models import (
    AnswerEvaluationSummary,
    AnswerJudgeVerdict,
    AnswerQualityMetrics,
    AnswerQuestionRunResult,
    EvaluationQuestion,
)
from app.schemas.chat import ChatResponse, CitationRead


def calculate_answer_quality_metrics(
    question: EvaluationQuestion,
    response: ChatResponse,
    *,
    verdict: AnswerJudgeVerdict | None,
    correctness_threshold: float,
) -> AnswerQualityMetrics:
    if not 0 <= correctness_threshold <= 1:
        raise ValueError("Correctness threshold must be between 0 and 1")

    matched_citation_count = 0
    matched_source_indices: set[int] = set()
    for citation in response.citations:
        citation_matches = _matched_source_indices(question, citation)
        if citation_matches:
            matched_citation_count += 1
            matched_source_indices.update(citation_matches)

    citation_count = len(response.citations)
    citation_precision = matched_citation_count / citation_count if citation_count else 0.0
    relevant_source_count = len(question.relevant_sources)
    citation_recall = (
        len(matched_source_indices) / relevant_source_count if relevant_source_count else 0.0
    )
    if question.answerable:
        answer_correct = (
            False
            if response.refused
            else (
                verdict.correctness_score >= correctness_threshold if verdict is not None else None
            )
        )
    else:
        answer_correct = None

    return AnswerQualityMetrics(
        refusal_correct=response.refused == (not question.answerable),
        answer_correct=answer_correct,
        correctness_score=(verdict.correctness_score if verdict is not None else None),
        faithfulness_score=(verdict.faithfulness_score if verdict is not None else None),
        citation_precision=round(citation_precision, 8),
        citation_recall=round(citation_recall, 8),
        matched_citation_count=matched_citation_count,
        cited_source_count=citation_count,
        matched_relevant_source_count=len(matched_source_indices),
        relevant_source_count=relevant_source_count,
    )


def summarize_answer_evaluation(
    results: Sequence[AnswerQuestionRunResult],
    *,
    dataset_question_count: int,
    approved_question_count: int,
    official: bool,
    pilot: bool,
    cost_currency: str,
) -> AnswerEvaluationSummary:
    answerable = [result for result in results if result.answerable]
    unanswerable = [result for result in results if not result.answerable]
    successful = [result for result in results if result.success]
    judged = [result for result in results if result.judge_call is not None]
    metrics = [result.metrics for result in results if result.metrics is not None]
    answerable_metrics = [result.metrics for result in answerable if result.metrics is not None]
    unanswerable_metrics = [result.metrics for result in unanswerable if result.metrics is not None]
    correctness_scores = [
        metric.correctness_score
        for metric in answerable_metrics
        if metric.correctness_score is not None
    ]
    faithfulness_scores = [
        metric.faithfulness_score
        for metric in answerable_metrics
        if metric.faithfulness_score is not None
    ]
    total_citations = sum(metric.cited_source_count for metric in answerable_metrics)
    matched_citations = sum(metric.matched_citation_count for metric in answerable_metrics)
    total_relevant_sources = sum(result.relevant_source_count for result in answerable)
    matched_relevant_sources = sum(
        metric.matched_relevant_source_count for metric in answerable_metrics
    )
    latencies = [result.latency_ms for result in successful]

    answer_total_tokens = 0
    answer_estimated_cost = Decimal("0")
    for result in successful:
        if result.response is None:
            continue
        for call in (result.response.query_rewrite_call, result.response.model_call):
            if call is not None:
                answer_total_tokens += call.total_tokens
                answer_estimated_cost += call.estimated_cost

    judge_total_tokens = sum(
        result.judge_call.total_tokens for result in judged if result.judge_call is not None
    )
    judge_estimated_cost = sum(
        (result.judge_call.estimated_cost for result in judged if result.judge_call is not None),
        start=Decimal("0"),
    )
    return AnswerEvaluationSummary(
        official=official,
        pilot=pilot,
        dataset_question_count=dataset_question_count,
        evaluated_question_count=len(results),
        approved_question_count=approved_question_count,
        answerable_count=len(answerable),
        unanswerable_count=len(unanswerable),
        successful_count=len(successful),
        success_rate=_ratio(len(successful), len(results)),
        judge_attempted_count=sum(
            result.success
            and result.answerable
            and result.response is not None
            and not result.response.refused
            for result in results
        ),
        judge_success_count=len(judged),
        answer_correctness_rate=_ratio(
            sum(metric.answer_correct is True for metric in answerable_metrics),
            len(answerable),
        ),
        average_correctness_score=_mean(correctness_scores),
        average_faithfulness_score=_mean(faithfulness_scores),
        citation_accuracy=_ratio(matched_citations, total_citations),
        citation_recall=_ratio(matched_relevant_sources, total_relevant_sources),
        refusal_accuracy=_ratio(
            sum(metric.refusal_correct for metric in metrics),
            len(results),
        ),
        unanswerable_refusal_rate=_ratio(
            sum(metric.refusal_correct for metric in unanswerable_metrics),
            len(unanswerable),
        ),
        average_latency_ms=round(_mean([float(value) for value in latencies]), 2),
        p95_latency_ms=_percentile_95(latencies),
        rerank_total_tokens=sum(
            result.response.rerank_total_tokens
            for result in successful
            if result.response is not None
        ),
        answer_total_tokens=answer_total_tokens,
        answer_estimated_cost=answer_estimated_cost,
        judge_total_tokens=judge_total_tokens,
        judge_estimated_cost=judge_estimated_cost,
        cost_currency=cost_currency,
    )


def _matched_source_indices(
    question: EvaluationQuestion,
    citation: CitationRead,
) -> list[int]:
    normalized_content = _normalize(citation.content)
    return [
        index
        for index, source in enumerate(question.relevant_sources)
        if source.document_name == citation.document_name
        and _normalize(source.evidence) in normalized_content
    ]


def _normalize(value: str) -> str:
    return "".join(value.lower().split())


def _ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 8)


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
