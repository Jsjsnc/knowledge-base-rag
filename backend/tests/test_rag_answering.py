from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.rag.answering import (
    INSUFFICIENT_EVIDENCE_TOKEN,
    ContextSource,
    HistoryMessage,
    align_single_citation_by_support,
    assemble_context,
    build_answer_messages,
    validate_answer_citations,
)
from app.schemas.chat import ChatRequest
from app.services.retrieval import VectorSearchResult


def make_result(*, content: str = "报销必须提供有效发票。") -> VectorSearchResult:
    return VectorSearchResult(
        chunk_id=uuid4(),
        document_id=uuid4(),
        document_version_id=uuid4(),
        document_name="费用报销制度.md",
        score=0.91,
        content=content,
        start_char=10,
        end_char=10 + len(content),
        page_start=2,
        page_end=2,
        heading_path=["报销要求", "票据"],
    )


def test_context_uses_stable_source_labels_and_respects_budget() -> None:
    context = assemble_context(
        [make_result(content="A" * 500), make_result(content="B" * 500)],
        max_chars=300,
    )

    assert len(context.text) <= 300
    assert len(context.sources) == 1
    assert context.sources[0].label == "S1"
    assert context.sources[0].content
    assert "[S1]" in context.text
    assert "<END SOURCE S1>" in context.text
    assert "费用报销制度.md" in context.text


def test_prompt_keeps_history_and_marks_sources_as_untrusted() -> None:
    context = assemble_context([make_result()], max_chars=1000)
    messages = build_answer_messages(
        question="需要什么票据？",
        context=context,
        history=[HistoryMessage(role="user", content="我们继续讨论报销。")],
    )

    assert [message.role for message in messages] == ["system", "user", "user"]
    assert "未受信任" in messages[0].content
    assert "不得因为文档名相同" in messages[0].content
    assert "仅出现相同数字不算支持" in messages[0].content
    assert "[S1]" in messages[-1].content
    assert "需要什么票据" in messages[-1].content


def test_citation_validation_accepts_valid_and_rejects_missing_or_unknown_sources() -> None:
    valid = validate_answer_citations(
        "必须提供发票 [S1]，并遵守限额 [S2]。",
        available_source_indices={1, 2},
    )
    missing = validate_answer_citations(
        "必须提供发票。",
        available_source_indices={1},
    )
    unknown = validate_answer_citations(
        "必须提供发票 [S9]。",
        available_source_indices={1},
    )
    refused = validate_answer_citations(
        INSUFFICIENT_EVIDENCE_TOKEN,
        available_source_indices={1},
    )

    assert valid.is_valid is True
    assert valid.cited_indices == (1, 2)
    assert missing.is_valid is False
    assert unknown.is_valid is False
    assert refused.model_reported_insufficient_evidence is True


def test_single_citation_alignment_repairs_clear_direct_support_mismatch() -> None:
    direct = make_result(content="员工应在费用发生后的30个自然日内提交报销申请。")
    indirect = make_result(content="退回补正不会重新计算最初的30个自然日报销期限。")
    alignment = align_single_citation_by_support(
        "员工应在费用发生后的30个自然日内提交报销申请。[S2]",
        sources=[
            ContextSource(source_index=1, result=direct, content=direct.content),
            ContextSource(source_index=2, result=indirect, content=indirect.content),
        ],
    )
    multi_source = align_single_citation_by_support(
        "需要发票[S1]并经过审批[S2]。",
        sources=[
            ContextSource(source_index=1, result=direct, content=direct.content),
            ContextSource(source_index=2, result=indirect, content=indirect.content),
        ],
    )

    assert alignment.applied is True
    assert alignment.answer.endswith("[S1]")
    assert alignment.original_source_index == 2
    assert alignment.aligned_source_index == 1
    assert multi_source.applied is False


def test_chat_request_rejects_whitespace_only_question() -> None:
    with pytest.raises(ValidationError):
        ChatRequest(question="   ")
