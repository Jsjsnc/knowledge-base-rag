import json
from pathlib import Path

from pydantic import ValidationError

from app.evaluation.models import EvaluationQuestion, ReviewStatus


class EvaluationDatasetError(ValueError):
    """Raised when retrieval ground truth is missing or internally inconsistent."""


def load_questions(path: Path) -> list[EvaluationQuestion]:
    if not path.is_file():
        raise EvaluationDatasetError(f"Evaluation dataset not found: {path}")

    questions: list[EvaluationQuestion] = []
    identifiers: set[str] = set()
    with path.open("r", encoding="utf-8") as source:
        for line_number, raw_line in enumerate(source, start=1):
            if not raw_line.strip():
                continue
            try:
                question = EvaluationQuestion.model_validate_json(raw_line)
            except (ValidationError, ValueError) as error:
                raise EvaluationDatasetError(
                    f"Invalid evaluation question on line {line_number}"
                ) from error
            if question.id in identifiers:
                raise EvaluationDatasetError(
                    f"Duplicate evaluation question id: {question.id}"
                )
            identifiers.add(question.id)
            questions.append(question)
    if not questions:
        raise EvaluationDatasetError("Evaluation dataset is empty")
    return questions


def require_reviewed_questions(
    questions: list[EvaluationQuestion],
    *,
    allow_unreviewed: bool,
) -> bool:
    pending = [
        question.id
        for question in questions
        if question.review_status is not ReviewStatus.APPROVED
    ]
    if pending and not allow_unreviewed:
        preview = ", ".join(pending[:5])
        raise EvaluationDatasetError(
            f"Dataset contains {len(pending)} unreviewed questions: {preview}"
        )
    return not pending


def validate_source_evidence(
    questions: list[EvaluationQuestion],
    *,
    documents_directory: Path,
) -> None:
    documents = {
        path.name: _normalize(path.read_text(encoding="utf-8"))
        for path in documents_directory.glob("*.md")
        if path.is_file()
    }
    errors: list[str] = []
    for question in questions:
        for source in question.relevant_sources:
            document = documents.get(source.document_name)
            if document is None:
                errors.append(
                    f"{question.id}: document not found: {source.document_name}"
                )
            elif _normalize(source.evidence) not in document:
                errors.append(
                    f"{question.id}: evidence not found in {source.document_name}"
                )
    if errors:
        preview = "; ".join(errors[:5])
        raise EvaluationDatasetError(
            f"Dataset contains {len(errors)} invalid source references: {preview}"
        )


def dataset_statistics(questions: list[EvaluationQuestion]) -> dict[str, object]:
    tag_counts: dict[str, int] = {}
    for question in questions:
        for tag in question.tags:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
    return {
        "question_count": len(questions),
        "answerable_count": sum(question.answerable for question in questions),
        "unanswerable_count": sum(not question.answerable for question in questions),
        "approved_count": sum(
            question.review_status is ReviewStatus.APPROVED
            for question in questions
        ),
        "pending_count": sum(
            question.review_status is ReviewStatus.PENDING
            for question in questions
        ),
        "tag_counts": dict(sorted(tag_counts.items())),
    }


def dump_statistics(questions: list[EvaluationQuestion]) -> str:
    return json.dumps(dataset_statistics(questions), ensure_ascii=False, indent=2)


def _normalize(value: str) -> str:
    return "".join(value.lower().split())
