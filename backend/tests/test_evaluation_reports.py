from pathlib import Path

import pytest

from app.services.evaluation_reports import EvaluationReportError, load_evaluation_overview


def test_published_showcase_loads_real_curated_evaluation_artifacts() -> None:
    results_root = Path(__file__).resolve().parents[2] / "evaluation-results"

    overview = load_evaluation_overview(results_root)

    assert overview.dataset.question_count == 50
    assert overview.dataset.approved_question_count == 50
    assert overview.dataset.document_count == 10
    assert overview.retrieval.official is True
    assert [mode.mode.value for mode in overview.retrieval.modes] == [
        "vector",
        "keyword",
        "hybrid",
        "hybrid_rerank",
    ]
    hybrid = next(mode for mode in overview.retrieval.modes if mode.mode.value == "hybrid")
    rerank = next(
        mode for mode in overview.retrieval.modes if mode.mode.value == "hybrid_rerank"
    )
    assert hybrid.hit_at_1 == pytest.approx(0.93333333)
    assert hybrid.mrr == pytest.approx(0.96296296)
    assert rerank.rerank_total_tokens == 252336
    assert [run.total_chunks for run in overview.chunk_ablation] == [73, 42, 26]
    assert [run.selected for run in overview.chunk_ablation] == [True, False, False]
    assert overview.answer_quality.pilot is True
    assert overview.answer_quality.official is False
    assert overview.answer_quality.evaluated_question_count == 5
    assert overview.answer_quality.cost_estimate_available is False


def test_showcase_rejects_manifest_path_traversal(tmp_path: Path) -> None:
    (tmp_path / "showcase.json").write_text(
        """{
          "version": 1,
          "dataset": {},
          "retrieval_mode_run": "../private",
          "chunk_runs": [],
          "answer_quality_run": {},
          "decisions": []
        }""",
        encoding="utf-8",
    )

    with pytest.raises(EvaluationReportError):
        load_evaluation_overview(tmp_path)
