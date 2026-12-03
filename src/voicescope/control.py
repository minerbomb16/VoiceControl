"""Turn a transcript into an action: known command first, agent otherwise."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .actions.log import ActionLog
from .agent import AgentResult, run_agent
from .commands import CommandRouter
from .tools import ToolError, ToolRegistry


@dataclass
class Outcome:
    """What happened with one transcript."""

    source: str  # "command" | "agent" | "none"
    done: str
    result: AgentResult | None = None


class Controller:
    def __init__(
        self,
        registry: ToolRegistry,
        router: CommandRouter,
        model: Any,
        *,
        log_path: Path,
        max_steps: int = 15,
        instructions: str | None = None,
    ) -> None:
        self._registry = registry
        self._router = router
        self._model = model
        self._log = ActionLog(log_path)
        self._max_steps = max_steps
        self._instructions = instructions

    def handle(
        self,
        transcript: str,
        *,
        stop_event: threading.Event | None = None,
    ) -> Outcome:
        """Run a command or the agent. Every action is logged."""
        if not transcript.strip():
            return Outcome("none", "")
        command = self._router.match(transcript)
        if command is not None:
            try:
                output = self._registry.call(command.tool, command.arguments)
            except ToolError as exc:
                self._log.record(command.tool, command.arguments, "command", str(exc))
                return Outcome("command", f"error: {exc}")
            self._log.record(command.tool, command.arguments, "command", "ok")
            return Outcome("command", str(output))
        try:
            result = run_agent(
                transcript,
                self._registry,
                self._model,
                max_steps=self._max_steps,
                stop_event=stop_event,
                instructions=self._instructions,
            )
        except Exception as exc:  # keep the worker alive when the model fails
            return Outcome("agent", f"error: {exc}")
        for step in result.history:
            self._log.record(step.tool, step.arguments, "agent", step.error or "ok")
        return Outcome("agent", result.done or "", result)
