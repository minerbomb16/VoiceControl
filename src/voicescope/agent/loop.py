"""The agent loop: send the request, run the tool, report back, repeat.

The loop knows nothing about where the model runs. It calls
``model.respond(request)`` and expects a dictionary with either a tool call
or a final answer.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from ..tools import ToolError, ToolRegistry

DEFAULT_MAX_STEPS = 15


@dataclass(frozen=True)
class AgentStep:
    """One tool call made by the agent."""

    tool: str
    arguments: dict[str, Any]
    error: str | None
    result: str | None


@dataclass
class AgentResult:
    steps: int
    done: str | None
    history: list[AgentStep] = field(default_factory=list)


def run_agent(
    transcript: str,
    registry: ToolRegistry,
    model: Any,
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    stop_event: threading.Event | None = None,
    instructions: str | None = None,
    tool_guard: Callable[[str, dict[str, Any]], str | None] | None = None,
    tool_succeeded: Callable[[str, dict[str, Any]], None] | None = None,
) -> AgentResult:
    """Run the agent until it reports completion, the step limit or an abort."""
    messages: list[dict[str, Any]] = []
    if instructions:
        messages.append({"role": "system", "content": instructions})
    messages.append({"role": "user", "content": transcript})
    history: list[AgentStep] = []
    executed: set[tuple[str, str]] = set()
    for _ in range(max_steps):
        if stop_event is not None and stop_event.is_set():
            break
        response = model.respond({"messages": messages, "tools": registry.schemas()})
        if "done" in response:
            return AgentResult(steps=len(history) + 1, done=str(response["done"]), history=history)
        name = response.get("tool")
        if not name:
            break
        arguments = response.get("arguments") or {}
        build_assistant = getattr(model, "assistant_message", None)
        if build_assistant is not None:
            messages.append(build_assistant(response))
        signature = (str(name), json.dumps(arguments, sort_keys=True, default=str))
        if signature in executed:
            error = "Duplicate call ignored; this action already succeeded. Do not repeat it."
            history.append(AgentStep(name, arguments, error, None))
            messages.append(_tool_message(model, response, f"error: {error}"))
            continue
        if name not in registry:
            error = f"Unknown tool '{name}'."
            history.append(AgentStep(name, arguments, error, None))
            messages.append(_tool_message(model, response, f"error: {error}"))
            continue
        if tool_guard is not None:
            denial = tool_guard(name, arguments)
            if denial:
                history.append(AgentStep(name, arguments, denial, None))
                messages.append(_tool_message(model, response, f"error: {denial}"))
                continue
        try:
            output = registry.call(name, arguments)
        except ToolError as exc:
            history.append(AgentStep(name, arguments, str(exc), None))
            messages.append(_tool_message(model, response, f"error: {exc}"))
            continue
        executed.add(signature)
        result_text = f"ok: {output}"
        history.append(AgentStep(name, arguments, None, str(output)))
        if tool_succeeded is not None:
            tool_succeeded(name, arguments)
        messages.append(_tool_message(model, response, result_text))
    return AgentResult(steps=len(history), done=None, history=history)


def _tool_message(model: Any, response: dict[str, Any], content: str) -> dict[str, Any]:
    """Use the provider's message format when it has one."""
    build = getattr(model, "tool_message", None)
    if build is not None:
        return build(response, content)
    return {"role": "tool", "content": content}
