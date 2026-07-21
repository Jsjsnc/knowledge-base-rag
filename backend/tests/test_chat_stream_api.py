import json
from uuid import uuid4

from app.api.v1.chat import _serialize_domain_event, _serialize_sse
from app.services.chat import AnswerStreamEvent


def test_sse_serializer_uses_named_event_and_single_json_data_line() -> None:
    serialized = _serialize_sse("delta", {"text": "第一行\n第二行"})

    assert serialized.startswith("event: delta\ndata: ")
    assert serialized.endswith("\n\n")
    data_line = serialized.splitlines()[1]
    assert json.loads(data_line.removeprefix("data: ")) == {"text": "第一行\n第二行"}


def test_status_event_serializes_conversation_uuid_as_json_string() -> None:
    conversation_id = uuid4()

    serialized = _serialize_domain_event(
        AnswerStreamEvent(
            "status",
            {"phase": "generating", "conversation_id": conversation_id},
        )
    )
    data_line = serialized.splitlines()[1]

    assert json.loads(data_line.removeprefix("data: "))["conversation_id"] == str(
        conversation_id
    )
