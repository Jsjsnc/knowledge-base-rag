from pathlib import Path

from app.evaluation.models import (
    CorpusDocumentSummary,
    CorpusInspection,
    CorpusVariantSummary,
    EvaluationQuestion,
)
from app.ingestion.chunking import BoundaryAwareChunker
from app.ingestion.parsers import parse_document


class CorpusInspectionError(ValueError):
    """Raised when a corpus cannot be inspected with the requested variants."""


def inspect_markdown_corpus(
    documents_directory: Path,
    *,
    chunk_sizes: list[int],
    overlap_ratio: float,
) -> CorpusInspection:
    paths = sorted(path for path in documents_directory.glob("*.md") if path.is_file())
    if not paths:
        raise CorpusInspectionError(
            f"No Markdown documents found in: {documents_directory}"
        )
    normalized_sizes = sorted(set(chunk_sizes))
    if not normalized_sizes or normalized_sizes[0] < 100:
        raise CorpusInspectionError("Chunk sizes must contain integers of at least 100")
    if not 0 <= overlap_ratio < 0.5:
        raise CorpusInspectionError("Overlap ratio must be at least 0 and below 0.5")

    parsed_documents = [
        (path, parse_document(path, path.suffix.lower())) for path in paths
    ]
    variants: dict[str, CorpusVariantSummary] = {}
    chunks_by_document: dict[str, dict[str, int]] = {
        path.name: {} for path, _ in parsed_documents
    }
    for chunk_size in normalized_sizes:
        overlap = round(chunk_size * overlap_ratio)
        chunker = BoundaryAwareChunker(chunk_size=chunk_size, overlap=overlap)
        counts = {
            path.name: len(chunker.split(parsed.text, parsed.source_spans))
            for path, parsed in parsed_documents
        }
        key = str(chunk_size)
        for document_name, count in counts.items():
            chunks_by_document[document_name][key] = count
        total_chunks = sum(counts.values())
        variants[key] = CorpusVariantSummary(
            chunk_size=chunk_size,
            chunk_overlap=overlap,
            total_chunks=total_chunks,
            minimum_chunks_per_document=min(counts.values()),
            maximum_chunks_per_document=max(counts.values()),
            average_chunks_per_document=round(total_chunks / len(counts), 2),
        )

    return CorpusInspection(
        documents=[
            CorpusDocumentSummary(
                document_name=path.name,
                character_count=parsed.character_count,
                chunks=chunks_by_document[path.name],
            )
            for path, parsed in parsed_documents
        ],
        variants=variants,
    )


def validate_evidence_chunk_coverage(
    questions: list[EvaluationQuestion],
    documents_directory: Path,
    *,
    chunk_sizes: list[int],
    overlap_ratio: float,
) -> dict[str, int]:
    paths = {
        path.name: path
        for path in documents_directory.glob("*.md")
        if path.is_file()
    }
    relevant_source_count = sum(
        len(question.relevant_sources) for question in questions
    )
    coverage: dict[str, int] = {}
    errors: list[str] = []
    for chunk_size in sorted(set(chunk_sizes)):
        overlap = round(chunk_size * overlap_ratio)
        chunker = BoundaryAwareChunker(chunk_size=chunk_size, overlap=overlap)
        chunks_by_document: dict[str, list[str]] = {}
        for document_name, path in paths.items():
            parsed = parse_document(path, path.suffix.lower())
            chunks_by_document[document_name] = [
                _normalize(chunk.content)
                for chunk in chunker.split(parsed.text, parsed.source_spans)
            ]

        covered = 0
        for question in questions:
            for source in question.relevant_sources:
                evidence = _normalize(source.evidence)
                chunks = chunks_by_document.get(source.document_name, [])
                if any(evidence in chunk for chunk in chunks):
                    covered += 1
                else:
                    errors.append(
                        f"chunk_size={chunk_size} {question.id}: evidence split or "
                        f"missing in {source.document_name}"
                    )
        coverage[str(chunk_size)] = covered

    if errors:
        preview = "; ".join(errors[:8])
        raise CorpusInspectionError(
            f"Corpus contains {len(errors)} uncovered evidence references: {preview}"
        )
    return {
        "relevant_source_count": relevant_source_count,
        **coverage,
    }


def _normalize(value: str) -> str:
    return "".join(value.lower().split())
