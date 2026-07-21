import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.evaluation.models import AnswerEvaluationSummary, EvaluationSummary, ModeSummary
from app.schemas.evaluation import (
    AnswerQualityRunRead,
    ChunkEvaluationRunRead,
    EvaluationDatasetRead,
    EvaluationDecisionRead,
    EvaluationOverviewRead,
    ExperimentConfigurationRead,
    RetrievalEvaluationRunRead,
    RetrievalMetricsRead,
)


class EvaluationReportError(RuntimeError):
    """Published evaluation artifacts are missing, unsafe, or invalid."""


def _load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise EvaluationReportError(f"Cannot read evaluation artifact: {path.name}") from error
    if not isinstance(payload, dict):
        raise EvaluationReportError(f"Evaluation artifact must be a JSON object: {path.name}")
    return payload


def _safe_run_directory(root: Path, relative_path: str) -> Path:
    resolved_root = root.resolve()
    resolved_run = (resolved_root / relative_path).resolve()
    if not resolved_run.is_relative_to(resolved_root):
        raise EvaluationReportError("Evaluation manifest contains an unsafe run path")
    return resolved_run


def _configuration(config: dict[str, Any]) -> ExperimentConfigurationRead:
    experiment = config.get("experiment")
    if not isinstance(experiment, dict):
        raise EvaluationReportError("Evaluation config is missing experiment metadata")
    try:
        return ExperimentConfigurationRead.model_validate(experiment)
    except ValidationError as error:
        raise EvaluationReportError("Evaluation experiment metadata is invalid") from error


def _metrics(summary: ModeSummary) -> RetrievalMetricsRead:
    try:
        return RetrievalMetricsRead(
            mode=summary.mode,
            question_count=summary.question_count,
            successful_count=summary.successful_count,
            success_rate=summary.success_rate,
            hit_at_1=summary.hit_at_k["1"],
            hit_at_3=summary.hit_at_k["3"],
            recall_at_1=summary.recall_at_k["1"],
            recall_at_3=summary.recall_at_k["3"],
            mrr=summary.mrr,
            average_latency_ms=summary.average_latency_ms,
            p95_latency_ms=summary.p95_latency_ms,
            rerank_total_tokens=summary.rerank_total_tokens,
        )
    except KeyError as error:
        raise EvaluationReportError("Evaluation summary is missing required K metrics") from error


def _load_retrieval_run(root: Path, relative_path: str) -> RetrievalEvaluationRunRead:
    run_directory = _safe_run_directory(root, relative_path)
    config = _load_json(run_directory / "config.json")
    try:
        summary = EvaluationSummary.model_validate(_load_json(run_directory / "summary.json"))
        return RetrievalEvaluationRunRead(
            run_id=str(config["run_id"]),
            created_at=str(config["created_at"]),
            official=summary.official,
            configuration=_configuration(config),
            modes=[_metrics(mode) for mode in summary.modes.values()],
        )
    except (KeyError, ValidationError) as error:
        raise EvaluationReportError("Published retrieval evaluation is invalid") from error


def _load_chunk_run(
    root: Path,
    entry: dict[str, Any],
) -> ChunkEvaluationRunRead:
    relative_path = str(entry.get("path", ""))
    run_directory = _safe_run_directory(root, relative_path)
    config = _load_json(run_directory / "config.json")
    try:
        summary = EvaluationSummary.model_validate(_load_json(run_directory / "summary.json"))
        experiment = _configuration(config)
        hybrid = summary.modes["hybrid"]
        return ChunkEvaluationRunRead(
            run_id=str(config["run_id"]),
            created_at=str(config["created_at"]),
            official=summary.official,
            chunk_size=experiment.chunk_size,
            chunk_overlap=experiment.chunk_overlap,
            total_chunks=int(entry["total_chunks"]),
            selected=bool(entry.get("selected", False)),
            metrics=_metrics(hybrid),
        )
    except (KeyError, TypeError, ValueError, ValidationError) as error:
        raise EvaluationReportError("Published chunk evaluation is invalid") from error


def _load_answer_run(
    root: Path,
    entry: dict[str, Any],
) -> AnswerQualityRunRead:
    relative_path = str(entry.get("path", ""))
    run_directory = _safe_run_directory(root, relative_path)
    config = _load_json(run_directory / "config.json")
    experiment = config.get("experiment")
    if not isinstance(experiment, dict):
        raise EvaluationReportError("Answer evaluation config is missing experiment metadata")
    try:
        summary = AnswerEvaluationSummary.model_validate(
            _load_json(run_directory / "summary.json")
        )
        return AnswerQualityRunRead(
            run_id=str(config["run_id"]),
            created_at=str(config["created_at"]),
            official=summary.official,
            pilot=summary.pilot,
            human_reviewed=bool(entry.get("human_reviewed", False)),
            dataset_question_count=summary.dataset_question_count,
            evaluated_question_count=summary.evaluated_question_count,
            answerable_count=summary.answerable_count,
            unanswerable_count=summary.unanswerable_count,
            success_rate=summary.success_rate,
            answer_correctness_rate=summary.answer_correctness_rate,
            average_faithfulness_score=summary.average_faithfulness_score,
            citation_accuracy=summary.citation_accuracy,
            citation_recall=summary.citation_recall,
            refusal_accuracy=summary.refusal_accuracy,
            unanswerable_refusal_rate=summary.unanswerable_refusal_rate,
            average_latency_ms=summary.average_latency_ms,
            p95_latency_ms=summary.p95_latency_ms,
            answer_total_tokens=summary.answer_total_tokens,
            judge_total_tokens=summary.judge_total_tokens,
            answer_estimated_cost=summary.answer_estimated_cost,
            judge_estimated_cost=summary.judge_estimated_cost,
            cost_currency=summary.cost_currency,
            cost_estimate_available=bool(entry.get("cost_estimate_available", False)),
            llm_model=str(experiment["llm_model"]),
            judge_model=str(config["judge_model"]),
        )
    except (KeyError, ValidationError) as error:
        raise EvaluationReportError("Published answer evaluation is invalid") from error


def load_evaluation_overview(root: Path) -> EvaluationOverviewRead:
    """Load only the runs explicitly selected in the public showcase manifest."""
    manifest = _load_json(root / "showcase.json")
    try:
        dataset = EvaluationDatasetRead.model_validate(manifest["dataset"])
        retrieval = _load_retrieval_run(root, str(manifest["retrieval_mode_run"]))
        chunk_entries = manifest["chunk_runs"]
        answer_entry = manifest["answer_quality_run"]
        decisions = [
            EvaluationDecisionRead.model_validate(item) for item in manifest["decisions"]
        ]
        if not isinstance(chunk_entries, list) or not isinstance(answer_entry, dict):
            raise TypeError
        return EvaluationOverviewRead(
            manifest_version=int(manifest["version"]),
            dataset=dataset,
            retrieval=retrieval,
            chunk_ablation=[_load_chunk_run(root, item) for item in chunk_entries],
            answer_quality=_load_answer_run(root, answer_entry),
            decisions=decisions,
        )
    except (KeyError, TypeError, ValueError, ValidationError) as error:
        raise EvaluationReportError("Evaluation showcase manifest is invalid") from error
