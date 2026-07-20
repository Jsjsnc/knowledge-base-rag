import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from app.core.config import get_settings
from app.evaluation.corpus import (
    inspect_markdown_corpus,
    validate_evidence_chunk_coverage,
)
from app.evaluation.dataset import (
    EvaluationDatasetError,
    dataset_statistics,
    load_questions,
    validate_source_evidence,
)
from app.evaluation.runner import (
    EvaluationApiError,
    prepare_knowledge_base,
    run_retrieval_evaluation,
)
from app.rag.retrieval import RetrievalMode

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATASET = PROJECT_ROOT / "data" / "evaluation" / "retrieval_questions.jsonl"
DEFAULT_DOCUMENTS = PROJECT_ROOT / "data" / "samples"
DEFAULT_RESULTS = PROJECT_ROOT / "evaluation-results"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Knowledge Base RAG evaluation CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="validate the evaluation dataset")
    validate.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    validate.add_argument("--documents-dir", type=Path, default=DEFAULT_DOCUMENTS)
    validate.add_argument("--check-chunk-sizes", nargs="+", type=int)
    validate.add_argument("--overlap-ratio", type=float, default=0.15)

    inspect = subparsers.add_parser(
        "inspect-corpus",
        help="show deterministic chunk counts without calling model APIs",
    )
    inspect.add_argument("--documents-dir", type=Path, default=DEFAULT_DOCUMENTS)
    inspect.add_argument("--chunk-sizes", nargs="+", type=int, default=[300, 500, 800])
    inspect.add_argument("--overlap-ratio", type=float, default=0.15)

    prepare = subparsers.add_parser("prepare", help="create and index an evaluation KB")
    prepare.add_argument("--base-url", default="http://127.0.0.1:8000")
    prepare.add_argument("--documents-dir", type=Path, default=DEFAULT_DOCUMENTS)
    prepare.add_argument("--name")
    prepare.add_argument("--timeout", type=float, default=300.0)

    run = subparsers.add_parser("run", help="run retrieval modes and write artifacts")
    run.add_argument("--base-url", default="http://127.0.0.1:8000")
    run.add_argument("--knowledge-base-id", type=UUID, required=True)
    run.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    run.add_argument("--documents-dir", type=Path, default=DEFAULT_DOCUMENTS)
    run.add_argument(
        "--modes",
        nargs="+",
        choices=[mode.value for mode in RetrievalMode],
        default=[mode.value for mode in RetrievalMode],
    )
    run.add_argument("--top-k", type=int, default=10)
    run.add_argument("--k-values", nargs="+", type=int, default=[1, 3, 5, 10])
    run.add_argument("--output-dir", type=Path, default=DEFAULT_RESULTS)
    run.add_argument("--timeout", type=float, default=180.0)
    run.add_argument("--allow-unreviewed", action="store_true")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "validate":
            questions = load_questions(args.dataset)
            validate_source_evidence(
                questions,
                documents_directory=args.documents_dir,
            )
            statistics = dataset_statistics(questions)
            if args.check_chunk_sizes:
                statistics["chunk_evidence_coverage"] = (
                    validate_evidence_chunk_coverage(
                        questions,
                        args.documents_dir,
                        chunk_sizes=args.check_chunk_sizes,
                        overlap_ratio=args.overlap_ratio,
                    )
                )
            print(json.dumps(statistics, ensure_ascii=False, indent=2))
            return
        if args.command == "inspect-corpus":
            inspection = inspect_markdown_corpus(
                args.documents_dir,
                chunk_sizes=args.chunk_sizes,
                overlap_ratio=args.overlap_ratio,
            )
            print(inspection.model_dump_json(indent=2))
            return
        if args.command == "prepare":
            document_paths = sorted(args.documents_dir.glob("*.md"))
            name = args.name or (
                "Retrieval Evaluation "
                + datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
            )
            knowledge_base_id = asyncio.run(
                prepare_knowledge_base(
                    base_url=args.base_url,
                    name=name,
                    document_paths=document_paths,
                    timeout_seconds=args.timeout,
                )
            )
            print(f"knowledge_base_id={knowledge_base_id}")
            return
        if args.command == "run":
            questions = load_questions(args.dataset)
            validate_source_evidence(
                questions,
                documents_directory=args.documents_dir,
            )
            artifacts = asyncio.run(
                run_retrieval_evaluation(
                    base_url=args.base_url,
                    knowledge_base_id=args.knowledge_base_id,
                    questions=questions,
                    dataset_path=args.dataset,
                    modes=[RetrievalMode(value) for value in args.modes],
                    top_k=args.top_k,
                    k_values=args.k_values,
                    output_root=args.output_dir,
                    allow_unreviewed=args.allow_unreviewed,
                    timeout_seconds=args.timeout,
                    experiment_context=_experiment_context(),
                )
            )
            print(f"report={artifacts.report_path}")
            return
    except (
        EvaluationDatasetError,
        EvaluationApiError,
        ValueError,
    ) as error:
        parser.error(str(error))


def _experiment_context() -> dict[str, object]:
    settings = get_settings()
    return {
        "app_version": settings.app_version,
        "environment": settings.environment,
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model,
        "embedding_dimension": settings.embedding_dimension,
        "rerank_provider": settings.rerank_provider,
        "rerank_model": settings.rerank_model,
        "retrieval_candidate_k": settings.retrieval_candidate_k,
        "retrieval_rrf_k": settings.retrieval_rrf_k,
    }


if __name__ == "__main__":
    main()
