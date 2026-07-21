import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from time import perf_counter
from uuid import UUID

import httpx

from app.evaluation.answer_judging import AnswerJudge, AnswerJudgeError
from app.evaluation.answer_metrics import (
    calculate_answer_quality_metrics,
    summarize_answer_evaluation,
)
from app.evaluation.dataset import require_reviewed_questions
from app.evaluation.models import (
    AnswerEvaluationSummary,
    AnswerQuestionRunResult,
    EvaluationQuestion,
    JudgeCallResult,
)
from app.schemas.chat import ChatResponse


class PaidRunConfirmationError(ValueError):
    """Raised before any request when a paid evaluation was not confirmed."""


@dataclass(frozen=True, slots=True)
class AnswerEvaluationArtifacts:
    run_directory: Path
    config_path: Path
    raw_results_path: Path
    summary_path: Path
    report_path: Path
    summary: AnswerEvaluationSummary


def require_paid_run_confirmation(*, confirmed: bool) -> None:
    if not confirmed:
        raise PaidRunConfirmationError(
            "Answer evaluation calls both the RAG answer model and the judge model; "
            "pass --confirm-paid-run to continue"
        )


async def run_answer_evaluation(
    *,
    base_url: str,
    knowledge_base_id: UUID,
    questions: list[EvaluationQuestion],
    dataset_path: Path,
    dataset_question_count: int,
    approved_question_count: int,
    top_k: int,
    correctness_threshold: float,
    output_root: Path,
    allow_unreviewed: bool,
    confirmed_paid_run: bool,
    timeout_seconds: float,
    judge: AnswerJudge,
    judge_input_cost_per_million_tokens: Decimal,
    judge_output_cost_per_million_tokens: Decimal,
    cost_currency: str,
    api_token: str | None = None,
    experiment_context: dict[str, object] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    now: datetime | None = None,
) -> AnswerEvaluationArtifacts:
    require_paid_run_confirmation(confirmed=confirmed_paid_run)
    if not questions:
        raise ValueError("At least one answer evaluation question is required")
    if dataset_question_count < len(questions):
        raise ValueError("Dataset question count cannot be smaller than selected questions")
    if not 0 <= correctness_threshold <= 1:
        raise ValueError("Correctness threshold must be between 0 and 1")

    reviewed = require_reviewed_questions(
        questions,
        allow_unreviewed=allow_unreviewed,
    )
    pilot = len(questions) < dataset_question_count
    official = reviewed and not pilot
    run_time = now or datetime.now(UTC)
    run_id = run_time.strftime("%Y%m%dT%H%M%S_%fZ")
    run_directory = output_root / run_id
    run_directory.mkdir(parents=True, exist_ok=False)
    config = {
        "run_id": run_id,
        "created_at": run_time.isoformat(),
        "official": official,
        "pilot": pilot,
        "base_url": base_url.rstrip("/"),
        "knowledge_base_id": str(knowledge_base_id),
        "dataset_path": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "dataset_question_count": dataset_question_count,
        "selected_question_ids": [question.id for question in questions],
        "top_k": top_k,
        "correctness_threshold": correctness_threshold,
        "judge_provider": judge.provider_name,
        "judge_model": judge.model_name,
        "experiment": experiment_context or {},
    }
    config_path = run_directory / "config.json"
    config_path.write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    results: list[AnswerQuestionRunResult] = []
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=timeout_seconds,
        transport=transport,
        headers=(
            {"Authorization": f"Bearer {api_token.strip()}"}
            if api_token and api_token.strip()
            else {}
        ),
    ) as client:
        for question in questions:
            results.append(
                await _evaluate_answer_question(
                    client,
                    knowledge_base_id=knowledge_base_id,
                    question=question,
                    top_k=top_k,
                    correctness_threshold=correctness_threshold,
                    judge=judge,
                    judge_input_cost_per_million_tokens=(judge_input_cost_per_million_tokens),
                    judge_output_cost_per_million_tokens=(judge_output_cost_per_million_tokens),
                    cost_currency=cost_currency,
                )
            )

    raw_results_path = run_directory / "raw_results.jsonl"
    with raw_results_path.open("w", encoding="utf-8", newline="\n") as output:
        for result in results:
            output.write(result.model_dump_json() + "\n")

    summary = summarize_answer_evaluation(
        results,
        dataset_question_count=dataset_question_count,
        approved_question_count=approved_question_count,
        official=official,
        pilot=pilot,
        cost_currency=cost_currency,
    )
    summary_path = run_directory / "summary.json"
    summary_path.write_text(summary.model_dump_json(indent=2), encoding="utf-8")
    report_path = run_directory / "report.md"
    report_path.write_text(
        render_answer_report(summary, config=config),
        encoding="utf-8",
    )
    return AnswerEvaluationArtifacts(
        run_directory=run_directory,
        config_path=config_path,
        raw_results_path=raw_results_path,
        summary_path=summary_path,
        report_path=report_path,
        summary=summary,
    )


async def _evaluate_answer_question(
    client: httpx.AsyncClient,
    *,
    knowledge_base_id: UUID,
    question: EvaluationQuestion,
    top_k: int,
    correctness_threshold: float,
    judge: AnswerJudge,
    judge_input_cost_per_million_tokens: Decimal,
    judge_output_cost_per_million_tokens: Decimal,
    cost_currency: str,
) -> AnswerQuestionRunResult:
    started_at = perf_counter()
    try:
        http_response = await client.post(
            f"/api/v1/knowledge-bases/{knowledge_base_id}/chat",
            json={"question": question.question, "top_k": top_k},
        )
        latency_ms = _elapsed_ms(started_at)
        if http_response.status_code != 200:
            return _failed_result(
                question,
                latency_ms=latency_ms,
                status_code=http_response.status_code,
                error=f"Chat API returned HTTP {http_response.status_code}",
            )
        response = ChatResponse.model_validate(http_response.json())
    except (httpx.HTTPError, ValueError) as error:
        return _failed_result(
            question,
            latency_ms=_elapsed_ms(started_at),
            status_code=None,
            error=f"Chat request failed: {type(error).__name__}",
        )

    judge_call: JudgeCallResult | None = None
    judge_error: str | None = None
    verdict = None
    if question.answerable and not response.refused:
        try:
            evaluation = await judge.evaluate(
                question=question.question,
                expected_answer=question.expected_answer or "",
                generated_answer=response.answer,
                citations=response.citations,
            )
            verdict = evaluation.verdict
            completion = evaluation.completion
            judge_call = JudgeCallResult(
                provider=judge.provider_name,
                model=judge.model_name,
                input_tokens=completion.input_tokens,
                output_tokens=completion.output_tokens,
                total_tokens=completion.total_tokens,
                latency_ms=evaluation.latency_ms,
                estimated_cost=_estimate_cost(
                    input_tokens=completion.input_tokens,
                    output_tokens=completion.output_tokens,
                    input_cost=judge_input_cost_per_million_tokens,
                    output_cost=judge_output_cost_per_million_tokens,
                ),
                cost_currency=cost_currency,
                provider_request_id=completion.provider_request_id,
                verdict=evaluation.verdict,
            )
        except AnswerJudgeError as error:
            judge_error = f"Judge failed: {type(error).__name__}"

    metrics = calculate_answer_quality_metrics(
        question,
        response,
        verdict=verdict,
        correctness_threshold=correctness_threshold,
    )
    return AnswerQuestionRunResult(
        question_id=question.id,
        question=question.question,
        expected_answer=question.expected_answer,
        answerable=question.answerable,
        relevant_source_count=len(question.relevant_sources),
        success=True,
        latency_ms=latency_ms,
        status_code=http_response.status_code,
        response=response,
        metrics=metrics,
        judge_call=judge_call,
        judge_error=judge_error,
    )


def _failed_result(
    question: EvaluationQuestion,
    *,
    latency_ms: int,
    status_code: int | None,
    error: str,
) -> AnswerQuestionRunResult:
    return AnswerQuestionRunResult(
        question_id=question.id,
        question=question.question,
        expected_answer=question.expected_answer,
        answerable=question.answerable,
        relevant_source_count=len(question.relevant_sources),
        success=False,
        latency_ms=latency_ms,
        status_code=status_code,
        error=error,
    )


def render_answer_report(
    summary: AnswerEvaluationSummary,
    *,
    config: dict[str, object],
) -> str:
    if summary.pilot:
        status = "PILOT - SUBSET ONLY"
    elif summary.official:
        status = "OFFICIAL"
    else:
        status = "DRAFT - UNREVIEWED DATASET"
    return "\n".join(
        [
            "# Answer Quality Evaluation Report",
            "",
            f"> Status: **{status}**",
            "",
            f"- Run: `{config['run_id']}`",
            f"- Dataset SHA-256: `{config['dataset_sha256']}`",
            (f"- Questions: {summary.evaluated_question_count}/{summary.dataset_question_count}"),
            f"- Judge: `{config['judge_provider']}/{config['judge_model']}`",
            f"- Success rate: {_percent(summary.success_rate)}",
            (f"- Judge success: {summary.judge_success_count}/{summary.judge_attempted_count}"),
            f"- Answer correctness: {_percent(summary.answer_correctness_rate)}",
            (f"- Average correctness score: {summary.average_correctness_score:.4f}"),
            (f"- Average faithfulness score: {summary.average_faithfulness_score:.4f}"),
            f"- Citation accuracy: {_percent(summary.citation_accuracy)}",
            f"- Citation recall: {_percent(summary.citation_recall)}",
            f"- Refusal accuracy: {_percent(summary.refusal_accuracy)}",
            (f"- Unanswerable refusal rate: {_percent(summary.unanswerable_refusal_rate)}"),
            f"- Average/P95 latency: {summary.average_latency_ms:.2f}/{summary.p95_latency_ms} ms",
            f"- Rerank tokens: {summary.rerank_total_tokens}",
            (
                "- Answer tokens/cost: "
                f"{summary.answer_total_tokens} / "
                f"{summary.answer_estimated_cost} {summary.cost_currency}"
            ),
            (
                "- Judge tokens/cost: "
                f"{summary.judge_total_tokens} / "
                f"{summary.judge_estimated_cost} {summary.cost_currency}"
            ),
            "",
            (
                "LLM judge scores require human spot-checking and must not be treated as "
                "objective ground truth."
            ),
            (
                "Cost values use configured model prices; a zero-price configuration means "
                "cost was not estimated and does not mean the calls were free."
            ),
            "",
        ]
    )


def _estimate_cost(
    *,
    input_tokens: int,
    output_tokens: int,
    input_cost: Decimal,
    output_cost: Decimal,
) -> Decimal:
    raw_cost = (
        Decimal(input_tokens) * input_cost + Decimal(output_tokens) * output_cost
    ) / Decimal(1_000_000)
    return raw_cost.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)


def _elapsed_ms(started_at: float) -> int:
    return max(0, round((perf_counter() - started_at) * 1000))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _percent(value: float) -> str:
    return f"{value * 100:.2f}%"
