import json

from app.api.v1.chat import _serialize_sse


def test_sse_serializer_uses_named_event_and_single_json_data_line() -> None:
    serialized = _serialize_sse("delta", {"text": "第一行\n第二行"})

    assert serialized.startswith("event: delta\ndata: ")
    assert serialized.endswith("\n\n")
    data_line = serialized.splitlines()[1]
    assert json.loads(data_line.removeprefix("data: ")) == {
        "text": "第一行\n第二行"
    }
