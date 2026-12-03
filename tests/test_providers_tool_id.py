from __future__ import annotations

from voicescope.agent.providers import OpenAICompatibleModel


class FakeServer:
    def __init__(self, responses: list[dict]) -> None:
        self._responses = list(responses)
        self.requests: list[dict] = []

    def __call__(self, payload: dict) -> dict:
        self.requests.append(payload)
        return self._responses.pop(0)


def test_tool_result_carries_the_call_id_so_the_model_can_match_it() -> None:
    server = FakeServer([
        {"choices": [{"message": {"tool_calls": [{
            "id": "call_abc", "type": "function",
            "function": {"name": "screenshot", "arguments": "{}"},
        }]}}]},
        {"choices": [{"message": {"content": "I can see the desktop."}}]},
    ])
    model = OpenAICompatibleModel("http://localhost:11434", "test-model", post=server)

    first = model.respond({"messages": [{"role": "user", "content": "look"}], "tools": []})

    assert first["call_id"] == "call_abc"

    # The loop must be able to build a valid tool message from this response.
    tool_message = model.tool_message(first, "ok: image data")
    assert tool_message == {
        "role": "tool",
        "tool_call_id": "call_abc",
        "content": "ok: image data",
    }
