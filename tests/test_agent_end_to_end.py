from __future__ import annotations

from voicescope.agent import run_agent
from voicescope.agent.providers import OpenAICompatibleModel
from voicescope.tools import ToolRegistry


class FakeServer:
    def __init__(self, responses: list[dict]) -> None:
        self._responses = list(responses)
        self.requests: list[dict] = []

    def __call__(self, payload: dict) -> dict:
        self.requests.append(payload)
        return self._responses.pop(0)


def _registry(calls: list[int]) -> ToolRegistry:
    registry = ToolRegistry()

    @registry.register(description="Set the master volume.")
    def set_volume(level: int) -> str:
        calls.append(level)
        return "ok"

    return registry


def test_loop_sends_tool_results_with_the_matching_call_id() -> None:
    calls: list[int] = []
    server = FakeServer([
        {"choices": [{"message": {"tool_calls": [{
            "id": "call_7", "type": "function",
            "function": {"name": "set_volume", "arguments": "{\"level\": 40}"},
        }]}}]},
        {"choices": [{"message": {"content": "Volume set to 40."}}]},
    ])
    model = OpenAICompatibleModel("http://localhost:11434", "test-model", post=server)

    result = run_agent("turn the volume to 40", _registry(calls), model)

    assert calls == [40]
    assert result.done == "Volume set to 40."
    second_request_messages = server.requests[1]["messages"]
    assert second_request_messages[-1]["tool_call_id"] == "call_7"
    assert second_request_messages[-1]["content"] == "ok: ok"


def test_loop_ends_when_the_model_returns_an_empty_answer() -> None:
    calls: list[int] = []
    server = FakeServer([{"choices": [{"message": {"content": ""}}]}])
    model = OpenAICompatibleModel("http://localhost:11434", "test-model", post=server)

    result = run_agent("hello", _registry(calls), model)

    assert result.done == ""
    assert calls == []
