from __future__ import annotations

import json
from typing import Any

from voicescope.agent.providers import OpenAICompatibleModel, first_tool_call


class FakeServer:
    """Stands in for the HTTP endpoint. Returns queued responses."""

    def __init__(self, responses: list[dict]) -> None:
        self._responses = list(responses)
        self.requests: list[dict] = []

    def __call__(self, payload: dict) -> dict:
        self.requests.append(payload)
        return self._responses.pop(0)


def test_model_sends_tools_and_messages_in_the_request() -> None:
    server = FakeServer([{"choices": [{"message": {"content": "Done."}}]}])
    model = OpenAICompatibleModel("http://localhost:11434", "test-model", post=server)

    model.respond({"messages": [{"role": "user", "content": "mute"}],
                   "tools": [{"type": "function", "function": {"name": "mute"}}]})

    body = server.requests[0]
    assert body["model"] == "test-model"
    assert body["stream"] is False
    assert body["messages"][0] == {"role": "user", "content": "mute"}
    assert body["tools"][0]["function"]["name"] == "mute"


def test_model_returns_a_tool_call_from_the_response() -> None:
    server = FakeServer([{"choices": [{"message": {"tool_calls": [{
        "id": "call_1",
        "type": "function",
        "function": {"name": "set_volume", "arguments": "{\"level\": 40}"},
    }]}}]}])
    model = OpenAICompatibleModel("http://localhost:11434", "test-model", post=server)

    response = model.respond({"messages": [], "tools": []})

    assert response == {"tool": "set_volume", "arguments": {"level": 40}, "call_id": "call_1"}


def test_model_returns_the_final_answer_when_there_is_no_tool_call() -> None:
    server = FakeServer([{"choices": [{"message": {"content": "Volume set."}}]}])
    model = OpenAICompatibleModel("http://localhost:11434", "test-model", post=server)

    response = model.respond({"messages": [], "tools": []})

    assert response == {"done": "Volume set."}


def test_model_reports_a_malformed_tool_call_as_an_error() -> None:
    server = FakeServer([{"choices": [{"message": {"tool_calls": [{
        "id": "call_1",
        "type": "function",
        "function": {"name": "set_volume", "arguments": "not json"},
    }]}}]}])
    model = OpenAICompatibleModel("http://localhost:11434", "test-model", post=server)

    response = model.respond({"messages": [], "tools": []})

    assert response["tool"] == "set_volume"
    assert response["arguments"] == {}


def test_first_tool_call_returns_none_without_calls() -> None:
    assert first_tool_call({"choices": [{"message": {"content": "hi"}}]}) is None
