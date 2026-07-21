import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from app.evaluation.corpus import (
    CorpusInspectionError,
    inspect_markdown_corpus,
    validate_evidence_chunk_coverage,
)
from app.evaluation.dataset import (
    EvaluationDatasetError,
    load_questions,
    require_reviewed_questions,
    validate_source_evidence,
)
from app.evaluation.metrics import calculate_question_metrics, summarize_mode
from app.evaluation.models import (
    EvaluationQuestion,
    QuestionRunResult,
    RelevantSource,
    ReviewStatus,
)
from app.evaluation.runner import (
    prepare_knowledge_base,
    run_retrieval_evaluation,
)
from app.rag.retrieval import RetrievalMode


def make_question(*, status: ReviewStatus = ReviewStatus.APPROVED) -> EvaluationQuestion:
    return EvaluationQuestion.model_validate(
        {
            "id": "expense-001",
            "question": "费用多久提交？",
            "answerable": True,
            "expected_answer": "30个自然日内。",
            "relevant_sources": [
                {
                    "document_name": "policy.md",
                    "evidence": "30个自然日内提交",
                }
            ],
            "tags": ["deadline"],
            "review_status": status,
        }
    )


def test_dataset_rejects_duplicates_and_requires_human_review(tmp_path: Path) -> None:
    question = make_question(status=ReviewStatus.PENDING)
    dataset = tmp_path / "questions.jsonl"
    dataset.write_text(
        question.model_dump_json() + "\n" + question.model_dump_json() + "\n",
        encoding="utf-8",
    )

    with pytest.raises(EvaluationDatasetError, match="Duplicate"):
        load_questions(dataset)
    with pytest.raises(EvaluationDatasetError, match="unreviewed"):
        require_reviewed_questions([question], allow_unreviewed=False)
    assert require_reviewed_questions([question], allow_unreviewed=True) is False


def test_source_evidence_must_exist_in_named_document(tmp_path: Path) -> None:
    (tmp_path / "policy.md").write_text(
        "员工应在30个自然日内提交。",
        encoding="utf-8",
    )
    validate_source_evidence([make_question()], documents_directory=tmp_path)

    missing = make_question().model_copy(
        update={
            "relevant_sources": [
                RelevantSource(
                    document_name="missing.md",
                    evidence="不存在",
                )
            ]
        }
    )
    with pytest.raises(EvaluationDatasetError, match="invalid source"):
        validate_source_evidence([missing], documents_directory=tmp_path)


def test_corpus_inspection_compares_chunk_variants(tmp_path: Path) -> None:
    (tmp_path / "long-policy.md").write_text(
        "# Policy\n\n" + ("This is a synthetic policy sentence. " * 80),
        encoding="utf-8",
    )

    inspection = inspect_markdown_corpus(
        tmp_path,
        chunk_sizes=[300, 800],
        overlap_ratio=0.15,
    )

    assert inspection.documents[0].character_count > 1000
    assert inspection.variants["300"].chunk_overlap == 45
    assert inspection.variants["800"].chunk_overlap == 120
    assert inspection.variants["300"].total_chunks > inspection.variants["800"].total_chunks


def test_chunk_coverage_rejects_evidence_split_across_chunks(tmp_path: Path) -> None:
    (tmp_path / "policy.md").write_text(
        ("甲" * 290) + "必须完整命中的关键证据" + ("乙" * 290),
        encoding="utf-8",
    )
    question = EvaluationQuestion.model_validate(
        {
            "id": "coverage-001",
            "question": "关键证据是什么？",
            "answerable": True,
            "expected_answer": "关键证据",
            "relevant_sources": [
                {
                    "document_name": "policy.md",
                    "evidence": "必须完整命中的关键证据",
                }
            ],
            "review_status": "approved",
        }
    )

    with pytest.raises(CorpusInspectionError, match="uncovered evidence"):
        validate_evidence_chunk_coverage(
            [question],
            tmp_path,
            chunk_sizes=[300],
            overlap_ratio=0,
        )


def test_metrics_calculate_hit_recall_mrr_and_p95() -> None:
    metrics = calculate_question_metrics(
        [set(), {0}, {1}],
        relevant_source_count=2,
        k_values=[1, 3],
    )
    runs = [
        QuestionRunResult(
            question_id="q-1",
            question="question",
            answerable=True,
            mode=RetrievalMode.VECTOR,
            success=True,
            latency_ms=10,
            metrics=metrics,
        ),
        QuestionRunResult(
            question_id="q-2",
            question="question",
            answerable=True,
            mode=RetrievalMode.VECTOR,
            success=True,
            latency_ms=40,
            metrics=metrics,
        ),
        QuestionRunResult(
            question_id="q-3",
            question="question",
            answerable=True,
            mode=RetrievalMode.VECTOR,
            success=False,
            latency_ms=80,
            error="request failed",
        ),
    ]

    summary = summarize_mode(RetrievalMode.VECTOR, runs, k_values=[1, 3])

    assert metrics.hit_at_k == {"1": False, "3": True}
    assert metrics.recall_at_k == {"1": 0.0, "3": 1.0}
    assert metrics.reciprocal_rank == 0.5
    assert summary.answerable_count == 3
    assert summary.successful_count == 2
    assert summary.success_rate == pytest.approx(2 / 3)
    assert summary.hit_at_k["3"] == pytest.approx(2 / 3)
    assert summary.mrr == pytest.approx(1 / 3)
    assert summary.average_latency_ms == 25.0
    assert summary.p95_latency_ms == 40


@pytest.mark.asyncio
async def test_prepare_and_run_write_reproducible_artifacts(tmp_path: Path) -> None:
    knowledge_base_id = uuid4()
    ingestion_job_id = uuid4()
    document_id = uuid4()
    version_id = uuid4()
    chunk_id = uuid4()
    ingestion_checks = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal ingestion_checks
        assert request.headers["Authorization"] == "Bearer eval-token"
        if request.url.path == "/api/v1/knowledge-bases":
            return httpx.Response(201, json={"id": str(knowledge_base_id)})
        if request.url.path.endswith("/documents"):
            return httpx.Response(
                201,
                json={
                    "ingestion_job": {
                        "id": str(ingestion_job_id),
                        "status": "PENDING",
                    }
                },
            )
        if request.url.path == f"/api/v1/ingestion-jobs/{ingestion_job_id}":
            ingestion_checks += 1
            return httpx.Response(
                200,
                json={
                    "status": "RUNNING" if ingestion_checks == 1 else "COMPLETED"
                },
            )
        if request.url.path.endswith("/search"):
            return httpx.Response(
                200,
                json={
                    "query": "费用多久提交？",
                    "mode": "vector",
                    "embedding_model": "test-embedding",
                    "vector_candidate_count": 1,
                    "keyword_candidate_count": 0,
                    "rerank_provider": None,
                    "rerank_model": None,
                    "rerank_total_tokens": 0,
                    "rerank_latency_ms": None,
                    "rerank_request_id": None,
                    "results": [
                        {
                            "chunk_id": str(chunk_id),
                            "document_id": str(document_id),
                            "document_version_id": str(version_id),
                            "document_name": "policy.md",
                            "score": 0.9,
                            "content": "员工应在30个自然日内提交。",
                            "start_char": 0,
                            "end_char": 16,
                            "page_start": None,
                            "page_end": None,
                            "heading_path": ["报销时限"],
                            "vector_score": 0.9,
                            "keyword_score": None,
                            "fusion_score": None,
                            "rerank_score": None,
                            "vector_rank": 1,
                            "keyword_rank": None,
                        }
                    ],
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    document = tmp_path / "policy.md"
    document.write_text("员工应在30个自然日内提交。", encoding="utf-8")
    prepared_id = await prepare_knowledge_base(
        base_url="https://evaluation.test",
        name="Evaluation Test",
        document_paths=[document],
        timeout_seconds=10,
        api_token="eval-token",
        poll_interval_seconds=0,
        transport=transport,
    )
    dataset = tmp_path / "questions.jsonl"
    dataset.write_text(make_question().model_dump_json() + "\n", encoding="utf-8")

    artifacts = await run_retrieval_evaluation(
        base_url="https://evaluation.test",
        knowledge_base_id=prepared_id,
        questions=[make_question()],
        dataset_path=dataset,
        modes=[RetrievalMode.VECTOR],
        top_k=3,
        k_values=[1, 3],
        output_root=tmp_path / "results",
        allow_unreviewed=False,
        timeout_seconds=10,
        api_token="eval-token",
        experiment_context={"chunk_size": 800, "embedding_model": "test"},
        transport=transport,
        now=datetime(2026, 7, 20, tzinfo=UTC),
    )

    assert prepared_id == knowledge_base_id
    assert ingestion_checks == 2
    assert artifacts.summary.official is True
    assert artifacts.summary.modes["vector"].hit_at_k["1"] == 1.0
    assert artifacts.summary.modes["vector"].successful_count == 1
    assert artifacts.config_path.is_file()
    assert artifacts.raw_results_path.is_file()
    assert artifacts.summary_path.is_file()
    assert "OFFICIAL" in artifacts.report_path.read_text(encoding="utf-8")
    raw_result = json.loads(artifacts.raw_results_path.read_text(encoding="utf-8"))
    assert raw_result["metrics"]["first_relevant_rank"] == 1
    assert raw_result["embedding_model"] == "test-embedding"
    assert raw_result["vector_candidate_count"] == 1
    config = json.loads(artifacts.config_path.read_text(encoding="utf-8"))
    assert config["experiment"]["chunk_size"] == 800
    assert "eval-token" not in artifacts.config_path.read_text(encoding="utf-8")
