from __future__ import annotations

import pytest

from voicescope.agent import AgentResult, AgentStep, run_agent
from voicescope.tools import ToolError, ToolRegistry


class ScriptedModel:
    """Model that returns prepared tool calls, one per turn."""

    def __init__(self, turns: list[dict]) -> None:
        self._turns = list(turns)
        self.requests: list[dict] = []

    def respond(self, request: dict) -> dict:
        self.requests.append(request)
        return self._turns.pop(0)


def _registry(calls: list[str]) -> ToolRegistry:
    registry = ToolRegistry()

    @registry.register(description="Open a program.")
    def launch(name: str) -> str:
        calls.append(name)
        return "opened"

    @registry.register(description="Read the screen.")
    def screenshot() -> str:
        calls.append("screenshot")
        return "image data"

    return registry


def test_agent_executes_a_tool_call_and_stops_when_done() -> None:
    calls: list[str] = []
    model = ScriptedModel([
        {"tool": "launch", "arguments": {"name": "notepad"}},
        {"done": "Opened notepad."},
    ])

    result = run_agent("open notepad", _registry(calls), model)

    assert calls == ["notepad"]
    assert result.done == "Opened notepad."
    assert result.steps == 2


def test_agent_sends_tool_results_back_to_the_model() -> None:
    calls: list[str] = []
    model = ScriptedModel([
        {"tool": "screenshot", "arguments": {}},
        {"done": "Done."},
    ])

    run_agent("look at the screen", _registry(calls), model)

    second_request = model.requests[1]
    assert second_request["messages"][-1]["role"] == "tool"
    assert second_request["messages"][-1]["content"] == "ok: image data"


def test_agent_reports_a_failed_tool_back_to_the_model() -> None:
    calls: list[str] = []
    model = ScriptedModel([
        {"tool": "no_such_tool", "arguments": {}},
        {"done": "Recovered."},
    ])

    run_agent("do something", _registry(calls), model)

    content = model.requests[1]["messages"][-1]["content"]
    assert "Unknown tool" in content
    assert "error" in content


def test_agent_stops_at_the_step_limit() -> None:
    calls: list[str] = []
    model = ScriptedModel([
        {"tool": "launch", "arguments": {"name": f"app_{index}"}}
        for index in range(10)
    ])

    result = run_agent("look around", _registry(calls), model, max_steps=3)

    assert result.steps == 3
    assert result.done is None
    assert len(calls) == 3


def test_agent_can_be_stopped_between_steps() -> None:
    calls: list[str] = []
    model = ScriptedModel([{"tool": "screenshot", "arguments": {}}] * 10)
    stop = __import__("threading").Event()
    stop.set()

    result = run_agent("look around", _registry(calls), model, stop_event=stop)

    assert result.steps == 0
    assert result.done is None
    assert calls == []


def test_agent_does_not_call_a_tool_the_registry_does_not_offer() -> None:
    calls: list[str] = []
    model = ScriptedModel([
        {"tool": "delete_everything", "arguments": {}},
        {"done": "I cannot do that."},
    ])

    result = run_agent("delete everything", _registry(calls), model)

    assert calls == []
    assert result.done == "I cannot do that."


def test_agent_result_exposes_the_action_history() -> None:
    calls: list[str] = []
    model = ScriptedModel([
        {"tool": "launch", "arguments": {"name": "calc"}},
        {"done": "Opened calc."},
    ])

    result = run_agent("open calc", _registry(calls), model)

    assert [(step.tool, step.arguments, step.error) for step in result.history] == [
        ("launch", {"name": "calc"}, None)
    ]
    assert isinstance(result.history[0], AgentStep)
