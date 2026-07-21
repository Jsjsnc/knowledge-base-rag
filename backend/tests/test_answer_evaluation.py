import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from app.evaluation.answer_judging import (
    AnswerJudgeError,
    JudgeEvaluation,
    build_judge_messages,
    parse_judge_verdict,
)
from app.evaluation.answer_runner import (
    PaidRunConfirmationError,
    run_answer_evaluation,
)
from app.evaluation.cli import _select_answer_questions
from app.evaluation.models import AnswerJudgeVerdict, EvaluationQuestion
from app.rag.llms import LLMCompletion
from app.schemas.chat import ChatResponse, CitationRead


class StubAnswerJudge:
    @property
    def provider_name(self) -> str:
        return "stub-judge"

    @property
    def model_name(self) -> str:
        return "stub-judge-v1"

    async def evaluate(
        self,
        *,
        question: str,
        expected_answer: str,
        generated_answer: str,
        citations: list[CitationRead],
    ) -> JudgeEvaluation:
        assert question
        assert expected_answer
        assert generated_answer
        assert citations
        return JudgeEvaluation(
            verdict=AnswerJudgeVerdict(
                correctness_score=0.9,
                faithfulness_score=0.95,
                correctness_reason="答案包含正确期限。",
                faithfulness_reason="结论由引用直接支持。",
            ),
            completion=LLMCompletion(
                content="unused",
                input_tokens=40,
                output_tokens=10,
                total_tokens=50,
                provider_request_id="judge-request",
            ),
            latency_ms=7,
        )


class FailingAnswerJudge(StubAnswerJudge):
    async def evaluate(
        self,
        *,
        question: str,
        expected_answer: str,
        generated_answer: str,
        citations: list[CitationRead],
    ) -> JudgeEvaluation:
        raise AnswerJudgeError("simulated invalid judge output")


def make_answerable_question() -> EvaluationQuestion:
    return EvaluationQuestion.model_validate(
        {
            "id": "answer-001",
            "question": "费用多久提交？",
            "answerable": True,
            "expected_answer": "员工应在30个自然日内提交。",
            "relevant_sources": [
                {
                    "document_name": "policy.md",
                    "evidence": "员工应在30个自然日内提交",
                }
            ],
            "review_status": "approved",
        }
    )


def make_unanswerable_question() -> EvaluationQuestion:
    return EvaluationQuestion.model_validate(
        {
            "id": "answer-002",
            "question": "制度是否规定咖啡补贴？",
            "answerable": False,
            "expected_answer": None,
            "relevant_sources": [],
            "review_status": "approved",
        }
    )


def make_chat_response(*, refused: bool) -> dict[str, object]:
    now = datetime(2026, 7, 21, tzinfo=UTC).isoformat()
    citations: list[dict[str, object]] = []
    model_call: dict[str, object] | None = None
    if not refused:
        citations = [
            {
                "source_index": 1,
                "document_chunk_id": str(uuid4()),
                "document_id": str(uuid4()),
                "document_version_id": str(uuid4()),
                "document_name": "policy.md",
                "content": "员工应在30个自然日内提交报销申请。",
                "score": 0.9,
                "vector_score": 0.8,
                "keyword_score": 0.7,
                "fusion_score": 0.03,
                "rerank_score": None,
                "vector_rank": 1,
                "keyword_rank": 1,
                "start_char": 0,
                "end_char": 20,
                "page_start": None,
                "page_end": None,
                "heading_path": ["期限"],
            }
        ]
        model_call = {
            "id": str(uuid4()),
            "provider": "test-answer-provider",
            "model": "test-answer-model",
            "purpose": "ANSWER_GENERATION",
            "status": "SUCCEEDED",
            "input_tokens": 100,
            "output_tokens": 20,
            "total_tokens": 120,
            "latency_ms": 30,
            "estimated_cost": "0.00032000",
            "cost_currency": "CNY",
            "provider_request_id": "answer-request",
            "created_at": now,
        }
    return {
        "conversation_id": str(uuid4()),
        "user_message_id": str(uuid4()),
        "assistant_message_id": str(uuid4()),
        "answer": (
            "根据当前知识库内容，无法找到足够证据回答该问题。"
            if refused
            else "员工应在30个自然日内提交 [S1]。"
        ),
        "retrieval_query": "制度是否规定咖啡补贴？" if refused else "费用多久提交？",
        "refused": refused,
        "refusal_reason": "INSUFFICIENT_RETRIEVAL_SCORE" if refused else None,
        "retrieval_mode": "hybrid",
        "rerank_provider": None,
        "rerank_model": None,
        "rerank_total_tokens": 0,
        "rerank_latency_ms": None,
        "citations": citations,
        "query_rewrite_call": None,
        "model_call": model_call,
    }


@pytest.mark.asyncio
async def test_paid_gate_stops_before_artifacts_or_requests(tmp_path: Path) -> None:
    called = False

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(500)

    with pytest.raises(PaidRunConfirmationError, match="confirm-paid-run"):
        await run_answer_evaluation(
            base_url="https://evaluation.test",
            knowledge_base_id=uuid4(),
            questions=[make_answerable_question()],
            dataset_path=tmp_path / "missing.jsonl",
            dataset_question_count=1,
            approved_question_count=1,
            top_k=5,
            correctness_threshold=0.8,
            output_root=tmp_path / "results",
            allow_unreviewed=False,
            confirmed_paid_run=False,
            timeout_seconds=10,
            judge=StubAnswerJudge(),
            judge_input_cost_per_million_tokens=Decimal("2"),
            judge_output_cost_per_million_tokens=Decimal("6"),
            cost_currency="CNY",
            transport=httpx.MockTransport(handler),
        )

    assert called is False
    assert not (tmp_path / "results").exists()


@pytest.mark.asyncio
async def test_answer_evaluation_writes_scores_costs_and_raw_results(
    tmp_path: Path,
) -> None:
    answerable = make_answerable_question()
    unanswerable = make_unanswerable_question().model_copy(update={"id": "unanswerable-001"})

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer answer-token"
        payload = json.loads(request.content)
        return httpx.Response(
            200,
            json=make_chat_response(refused=payload["question"] == unanswerable.question),
        )

    dataset = tmp_path / "questions.jsonl"
    dataset.write_text(
        answerable.model_dump_json() + "\n" + unanswerable.model_dump_json() + "\n",
        encoding="utf-8",
    )
    artifacts = await run_answer_evaluation(
        base_url="https://evaluation.test",
        knowledge_base_id=uuid4(),
        questions=[answerable, unanswerable],
        dataset_path=dataset,
        dataset_question_count=2,
        approved_question_count=2,
        top_k=5,
        correctness_threshold=0.8,
        output_root=tmp_path / "results",
        allow_unreviewed=False,
        confirmed_paid_run=True,
        timeout_seconds=10,
        judge=StubAnswerJudge(),
        judge_input_cost_per_million_tokens=Decimal("2"),
        judge_output_cost_per_million_tokens=Decimal("6"),
        cost_currency="CNY",
        api_token="answer-token",
        transport=httpx.MockTransport(handler),
        now=datetime(2026, 7, 21, tzinfo=UTC),
    )

    summary = artifacts.summary
    assert summary.official is True
    assert summary.pilot is False
    assert summary.success_rate == 1.0
    assert summary.judge_attempted_count == 1
    assert summary.judge_success_count == 1
    assert summary.answer_correctness_rate == 1.0
    assert summary.average_faithfulness_score == 0.95
    assert summary.citation_accuracy == 1.0
    assert summary.citation_recall == 1.0
    assert summary.refusal_accuracy == 1.0
    assert summary.unanswerable_refusal_rate == 1.0
    assert summary.answer_total_tokens == 120
    assert summary.answer_estimated_cost == Decimal("0.00032000")
    assert summary.judge_total_tokens == 50
    assert summary.judge_estimated_cost == Decimal("0.00014000")
    raw_results = [
        json.loads(line)
        for line in artifacts.raw_results_path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(raw_results) == 2
    assert raw_results[0]["response"]["answer"].endswith("[S1]。")
    assert raw_results[0]["judge_call"]["verdict"]["correctness_score"] == 0.9
    assert raw_results[1]["metrics"]["refusal_correct"] is True
    report = artifacts.report_path.read_text(encoding="utf-8")
    assert "OFFICIAL" in report
    assert "does not mean the calls were free" in report
    assert "answer-token" not in artifacts.config_path.read_text(
        encoding="utf-8"
    )


@pytest.mark.asyncio
async def test_subset_is_pilot_and_judge_failure_is_not_hidden(tmp_path: Path) -> None:
    question = make_answerable_question()
    dataset = tmp_path / "questions.jsonl"
    dataset.write_text(question.model_dump_json() + "\n", encoding="utf-8")
    artifacts = await run_answer_evaluation(
        base_url="https://evaluation.test",
        knowledge_base_id=uuid4(),
        questions=[question],
        dataset_path=dataset,
        dataset_question_count=50,
        approved_question_count=50,
        top_k=5,
        correctness_threshold=0.8,
        output_root=tmp_path / "results",
        allow_unreviewed=False,
        confirmed_paid_run=True,
        timeout_seconds=10,
        judge=FailingAnswerJudge(),
        judge_input_cost_per_million_tokens=Decimal("0"),
        judge_output_cost_per_million_tokens=Decimal("0"),
        cost_currency="CNY",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json=make_chat_response(refused=False))
        ),
    )

    assert artifacts.summary.pilot is True
    assert artifacts.summary.official is False
    assert artifacts.summary.judge_attempted_count == 1
    assert artifacts.summary.judge_success_count == 0
    assert artifacts.summary.answer_correctness_rate == 0
    assert "PILOT - SUBSET ONLY" in artifacts.report_path.read_text(encoding="utf-8")
    raw = json.loads(artifacts.raw_results_path.read_text(encoding="utf-8"))
    assert raw["judge_error"] == "Judge failed: AnswerJudgeError"


def test_judge_parser_accepts_json_fence_and_rejects_out_of_range_score() -> None:
    verdict = parse_judge_verdict(
        """```json
{"correctness_score":0.8,"faithfulness_score":1,
"correctness_reason":"基本正确","faithfulness_reason":"引用支持"}
```"""
    )
    assert verdict.correctness_score == 0.8

    with pytest.raises(ValueError):
        parse_judge_verdict(
            '{"correctness_score":2,"faithfulness_score":1,'
            '"correctness_reason":"错误","faithfulness_reason":"错误"}'
        )


def test_judge_prompt_forbids_common_knowledge_as_citation_support() -> None:
    response = ChatResponse.model_validate(make_chat_response(refused=False))
    messages = build_judge_messages(
        question="费用多久提交？",
        expected_answer="30个自然日内。",
        generated_answer=response.answer,
        citations=response.citations,
    )

    assert "禁止使用常识" in messages[0].content
    assert "未提供内容" in messages[0].content
    assert "correctness_score只能比较generated_answer与expected_answer" in messages[0].content
    assert "必须忽略[Sx]编号" in messages[0].content
    assert "不能因错误引用降低正确性" in messages[0].content
    assert "expected_answer只能帮助理解任务" in messages[0].content


def test_chat_response_fixture_matches_public_schema() -> None:
    response = ChatResponse.model_validate(make_chat_response(refused=False))
    assert response.citations[0].source_label == "S1"


def test_pilot_selection_includes_an_unanswerable_question() -> None:
    answerable = [
        make_answerable_question().model_copy(update={"id": f"answer-{index:03d}"})
        for index in range(1, 6)
    ]
    unanswerable = make_unanswerable_question().model_copy(update={"id": "unanswerable-001"})

    selected = _select_answer_questions(answerable + [unanswerable], limit=5)

    assert len(selected) == 5
    assert selected[-1].answerable is False
