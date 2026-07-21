import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import UUID

import httpx

from app.evaluation.dataset import require_reviewed_questions
from app.evaluation.metrics import calculate_question_metrics, summarize_mode
from app.evaluation.models import (
    EvaluationQuestion,
    EvaluationSummary,
    QuestionRunResult,
    RetrievedHit,
    ReviewStatus,
)
from app.rag.retrieval import RetrievalMode
from app.schemas.retrieval import VectorSearchHit, VectorSearchResponse


class EvaluationApiError(RuntimeError):
    """Raised when the local Knowledge Base RAG API cannot complete an operation."""


@dataclass(frozen=True, slots=True)
class EvaluationArtifacts:
    run_directory: Path
    config_path: Path
    raw_results_path: Path
    summary_path: Path
    report_path: Path
    summary: EvaluationSummary


async def prepare_knowledge_base(
    *,
    base_url: str,
    name: str,
    document_paths: list[Path],
    timeout_seconds: float,
    api_token: str | None = None,
    poll_interval_seconds: float = 1.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> UUID:
    if not document_paths:
        raise EvaluationApiError("No evaluation documents were provided")
    if poll_interval_seconds < 0:
        raise ValueError("Ingestion polling interval cannot be negative")
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=timeout_seconds,
        transport=transport,
        headers=_authorization_headers(api_token),
    ) as client:
        response = await client.post(
            "/api/v1/knowledge-bases",
            json={
                "name": name,
                "description": "Synthetic retrieval evaluation corpus",
            },
        )
        if response.status_code != 201:
            raise EvaluationApiError(
                f"Knowledge base creation failed with HTTP {response.status_code}"
            )
        try:
            knowledge_base_id = UUID(str(response.json()["id"]))
        except (KeyError, TypeError, ValueError) as error:
            raise EvaluationApiError(
                "Knowledge base creation returned an invalid response"
            ) from error

        for path in document_paths:
            if not path.is_file():
                raise EvaluationApiError(f"Evaluation document not found: {path}")
            upload = await client.post(
                f"/api/v1/knowledge-bases/{knowledge_base_id}/documents",
                files={"file": (path.name, path.read_bytes(), "text/markdown")},
            )
            if upload.status_code != 201:
                raise EvaluationApiError(
                    f"Document upload failed for {path.name} with HTTP {upload.status_code}"
                )
            try:
                ingestion_job = upload.json()["ingestion_job"]
                ingestion_status = str(ingestion_job["status"])
                ingestion_job_id = UUID(str(ingestion_job["id"]))
            except (KeyError, TypeError, ValueError) as error:
                raise EvaluationApiError(
                    f"Document upload returned an invalid response for {path.name}"
                ) from error
            if ingestion_status != "COMPLETED":
                await _wait_for_ingestion(
                    client,
                    job_id=ingestion_job_id,
                    document_name=path.name,
                    initial_status=ingestion_status,
                    timeout_seconds=timeout_seconds,
                    poll_interval_seconds=poll_interval_seconds,
                )
    return knowledge_base_id


async def run_retrieval_evaluation(
    *,
    base_url: str,
    knowledge_base_id: UUID,
    questions: list[EvaluationQuestion],
    dataset_path: Path,
    modes: list[RetrievalMode],
    top_k: int,
    k_values: list[int],
    output_root: Path,
    allow_unreviewed: bool,
    timeout_seconds: float,
    api_token: str | None = None,
    experiment_context: dict[str, object] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    now: datetime | None = None,
) -> EvaluationArtifacts:
    official = require_reviewed_questions(
        questions,
        allow_unreviewed=allow_unreviewed,
    )
    normalized_k = _validate_k_values(k_values, top_k=top_k)
    unique_modes = list(dict.fromkeys(modes))
    if not unique_modes:
        raise ValueError("At least one retrieval mode is required")

    run_time = now or datetime.now(UTC)
    run_id = run_time.strftime("%Y%m%dT%H%M%S_%fZ")
    run_directory = output_root / run_id
    run_directory.mkdir(parents=True, exist_ok=False)
    config = {
        "run_id": run_id,
        "created_at": run_time.isoformat(),
        "official": official,
        "base_url": base_url.rstrip("/"),
        "knowledge_base_id": str(knowledge_base_id),
        "dataset_path": str(dataset_path),
        "dataset_sha256": _sha256(dataset_path),
        "modes": [mode.value for mode in unique_modes],
        "top_k": top_k,
        "k_values": normalized_k,
        "question_count": len(questions),
        "experiment": experiment_context or {},
    }
    config_path = run_directory / "config.json"
    config_path.write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    results_by_mode: dict[RetrievalMode, list[QuestionRunResult]] = {
        mode: [] for mode in unique_modes
    }
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=timeout_seconds,
        transport=transport,
        headers=_authorization_headers(api_token),
    ) as client:
        for mode in unique_modes:
            for question in questions:
                result = await _evaluate_question(
                    client,
                    knowledge_base_id=knowledge_base_id,
                    question=question,
                    mode=mode,
                    top_k=top_k,
                    k_values=normalized_k,
                )
                results_by_mode[mode].append(result)

    raw_results_path = run_directory / "raw_results.jsonl"
    with raw_results_path.open("w", encoding="utf-8", newline="\n") as output:
        for mode in unique_modes:
            for result in results_by_mode[mode]:
                output.write(result.model_dump_json() + "\n")

    summary = EvaluationSummary(
        official=official,
        dataset_question_count=len(questions),
        approved_question_count=sum(
            question.review_status is ReviewStatus.APPROVED for question in questions
        ),
        answerable_question_count=sum(question.answerable for question in questions),
        modes={
            mode.value: summarize_mode(
                mode,
                results_by_mode[mode],
                k_values=normalized_k,
            )
            for mode in unique_modes
        },
    )
    summary_path = run_directory / "summary.json"
    summary_path.write_text(
        summary.model_dump_json(indent=2),
        encoding="utf-8",
    )
    report_path = run_directory / "report.md"
    report_path.write_text(
        render_report(summary, config=config, k_values=normalized_k),
        encoding="utf-8",
    )
    return EvaluationArtifacts(
        run_directory=run_directory,
        config_path=config_path,
        raw_results_path=raw_results_path,
        summary_path=summary_path,
        report_path=report_path,
        summary=summary,
    )


async def _evaluate_question(
    client: httpx.AsyncClient,
    *,
    knowledge_base_id: UUID,
    question: EvaluationQuestion,
    mode: RetrievalMode,
    top_k: int,
    k_values: list[int],
) -> QuestionRunResult:
    started_at = perf_counter()
    try:
        response = await client.post(
            f"/api/v1/knowledge-bases/{knowledge_base_id}/search",
            json={"query": question.question, "mode": mode.value, "top_k": top_k},
        )
        latency_ms = max(0, round((perf_counter() - started_at) * 1000))
        if response.status_code != 200:
            return QuestionRunResult(
                question_id=question.id,
                question=question.question,
                answerable=question.answerable,
                mode=mode,
                success=False,
                latency_ms=latency_ms,
                status_code=response.status_code,
                error=f"Search API returned HTTP {response.status_code}",
            )
        search_response = VectorSearchResponse.model_validate(response.json())
    except (httpx.HTTPError, ValueError) as error:
        latency_ms = max(0, round((perf_counter() - started_at) * 1000))
        return QuestionRunResult(
            question_id=question.id,
            question=question.question,
            answerable=question.answerable,
            mode=mode,
            success=False,
            latency_ms=latency_ms,
            error=f"Search request failed: {type(error).__name__}",
        )

    retrieved = [
        RetrievedHit(
            result=result,
            matched_source_indices=_matched_source_indices(question, result),
        )
        for result in search_response.results
    ]
    metrics = None
    if question.answerable:
        metrics = calculate_question_metrics(
            [set(item.matched_source_indices) for item in retrieved],
            relevant_source_count=len(question.relevant_sources),
            k_values=k_values,
        )
    return QuestionRunResult(
        question_id=question.id,
        question=question.question,
        answerable=question.answerable,
        mode=mode,
        success=True,
        latency_ms=latency_ms,
        status_code=response.status_code,
        metrics=metrics,
        retrieved=retrieved,
        embedding_model=search_response.embedding_model,
        vector_candidate_count=search_response.vector_candidate_count,
        keyword_candidate_count=search_response.keyword_candidate_count,
        rerank_provider=search_response.rerank_provider,
        rerank_model=search_response.rerank_model,
        rerank_total_tokens=search_response.rerank_total_tokens,
        rerank_latency_ms=search_response.rerank_latency_ms,
        rerank_request_id=search_response.rerank_request_id,
    )


def _matched_source_indices(
    question: EvaluationQuestion,
    result: VectorSearchHit,
) -> list[int]:
    content = _normalize(result.content)
    return [
        index
        for index, source in enumerate(question.relevant_sources)
        if source.document_name == result.document_name and _normalize(source.evidence) in content
    ]


def _normalize(value: str) -> str:
    return "".join(value.lower().split())


def _validate_k_values(k_values: list[int], *, top_k: int) -> list[int]:
    normalized = sorted(set(k_values))
    if not normalized or normalized[0] <= 0:
        raise ValueError("K values must contain positive integers")
    if normalized[-1] > top_k:
        raise ValueError("Evaluation top_k must be at least the largest metric K")
    return normalized


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


async def _wait_for_ingestion(
    client: httpx.AsyncClient,
    *,
    job_id: UUID,
    document_name: str,
    initial_status: str,
    timeout_seconds: float,
    poll_interval_seconds: float,
) -> None:
    if initial_status == "FAILED":
        raise EvaluationApiError(f"Document ingestion failed for {document_name}")
    if initial_status not in {"PENDING", "RUNNING"}:
        raise EvaluationApiError(
            f"Document ingestion returned unknown status {initial_status!r} "
            f"for {document_name}"
        )

    deadline = perf_counter() + timeout_seconds
    while perf_counter() < deadline:
        response = await client.get(f"/api/v1/ingestion-jobs/{job_id}")
        if response.status_code != 200:
            raise EvaluationApiError(
                f"Ingestion status check failed for {document_name} "
                f"with HTTP {response.status_code}"
            )
        try:
            payload = response.json()
            ingestion_status = str(payload["status"])
        except (KeyError, TypeError, ValueError) as error:
            raise EvaluationApiError(
                f"Ingestion status check returned an invalid response for {document_name}"
            ) from error

        if ingestion_status == "COMPLETED":
            return
        if ingestion_status == "FAILED":
            error_code = payload.get("error_code") or "UNKNOWN"
            raise EvaluationApiError(
                f"Document ingestion failed for {document_name} ({error_code})"
            )
        if ingestion_status not in {"PENDING", "RUNNING"}:
            raise EvaluationApiError(
                f"Document ingestion returned unknown status {ingestion_status!r} "
                f"for {document_name}"
            )
        remaining = deadline - perf_counter()
        if remaining > 0:
            await asyncio.sleep(min(poll_interval_seconds, remaining))

    raise EvaluationApiError(f"Document ingestion timed out for {document_name}")


def _authorization_headers(api_token: str | None) -> dict[str, str]:
    token = (api_token or "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def render_report(
    summary: EvaluationSummary,
    *,
    config: dict[str, object],
    k_values: list[int],
) -> str:
    status = "OFFICIAL" if summary.official else "DRAFT - UNREVIEWED DATASET"
    header_columns = [
        "Mode",
        "Success",
        *(f"Hit@{k}" for k in k_values),
        *(f"Recall@{k}" for k in k_values),
        "MRR",
        "Avg ms",
        "P95 ms",
        "Rerank tokens",
    ]
    rows: list[list[str]] = []
    for mode_name, mode in summary.modes.items():
        rows.append(
            [
                mode_name,
                _percent(mode.success_rate),
                *(_percent(mode.hit_at_k[str(k)]) for k in k_values),
                *(_percent(mode.recall_at_k[str(k)]) for k in k_values),
                f"{mode.mrr:.4f}",
                f"{mode.average_latency_ms:.2f}",
                str(mode.p95_latency_ms),
                str(mode.rerank_total_tokens),
            ]
        )
    table = [
        "| " + " | ".join(header_columns) + " |",
        "|" + "|".join("---" for _ in header_columns) + "|",
        *("| " + " | ".join(row) + " |" for row in rows),
    ]
    return "\n".join(
        [
            "# Retrieval Evaluation Report",
            "",
            f"> Status: **{status}**",
            "",
            f"- Run: `{config['run_id']}`",
            f"- Dataset SHA-256: `{config['dataset_sha256']}`",
            f"- Questions: {summary.dataset_question_count}",
            f"- Approved: {summary.approved_question_count}",
            f"- Answerable: {summary.answerable_question_count}",
            "",
            *table,
            "",
            "This report measures retrieval only. It is not an answer-quality report.",
            "",
        ]
    )


def _percent(value: float) -> str:
    return f"{value * 100:.2f}%"
