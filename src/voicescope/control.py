"""Turn a transcript into an action: known command first, agent otherwise."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .actions.log import ActionLog
from .actions.apps import find_applications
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

    def _tool_policy(
        self, transcript: str
    ) -> tuple[
        Callable[[str, dict[str, Any]], str | None],
        Callable[[str, dict[str, Any]], None],
    ]:
        """Build per-request guards for destructive or window-opening tools."""
        text = transcript.lower()
        tokens = set(re.findall(r"[a-z0-9+]+", text))
        open_words = {
            "open", "opening", "launch", "launching", "start", "starting",
            "run", "show", "showing", "focus", "focusing", "switch",
            "switching", "bring", "bringing", "pull", "pulling", "fire",
            "firing",
        }
        close_words = {"close", "quit", "exit", "terminate", "shut", "kill"}
        question_words = {"what", "where", "when", "why", "how", "who", "which", "whose"}
        state_words = {
            "is", "are", "was", "were", "be", "been", "being", "do", "does",
            "did", "have", "has", "had", "installed", "working", "works",
            "broken", "running", "closed", "available", "there",
        }
        action_words = {
            "add", "calculate", "compute", "sum", "multiply", "divide",
            "search", "find", "tell", "explain", "write", "type", "play",
            "pause", "set", "change", "make", "take", "screenshot", "volume",
            "mute", "unmute", "delete", "remove", "save", "copy", "paste",
            "cut", "select", "press", "click", "drag", "move", "resize",
            "minimize", "maximize", "hide",
        }
        negative_words = {
            "not", "never", "without", "don", "dont", "doesn", "isn", "wasn",
            "weren", "won", "wont", "cannot", "cant",
        }
        fillers = {
            "the", "a", "an", "app", "application", "program", "please", "now",
            "just", "only", "my", "our", "your", "this", "that", "it", "for",
            "me", "to", "on", "in", "with", "and", "up", "i", "want", "need",
            "would", "like", "use", "using", "let", "lets", "go", "get",
            "some", "plus", "vs", "browser", "web", "internet", "computer",
            "desktop", "screen", "microsoft", "google", "windows", "apple",
            "mozilla", "can", "could", "you", "we", "us", "ok", "okay",
        }
        open_intent = bool(tokens & open_words)
        close_intent = bool(tokens & close_words)
        opened = 0
        closed = 0

        close_query = re.sub(
            r"\b(close|quit|exit|terminate|shut|kill)\b", " ", text
        )
        close_matches = (
            find_applications(close_query, limit=4) if close_intent else []
        )

        def app_key(value: str) -> str:
            # Keep '+' so "Notepad" and "Notepad++" are different apps.
            return re.sub(r"[^a-z0-9+]", "", value.lower())

        allowed_close_name = (
            app_key(close_matches[0][0].name) if close_matches else ""
        )

        categories = {
            "browser": {
                "chrome", "googlechrome", "msedge", "microsoftedge", "edge",
                "firefox", "brave", "opera", "vivaldi",
            },
            "web": {
                "chrome", "googlechrome", "msedge", "microsoftedge", "edge",
                "firefox", "brave", "opera", "vivaldi",
            },
            "calculator": {"calculator", "calc"},
            "editor": {"notepad", "notepad++", "code", "wordpad"},
            "files": {"explorer", "fileexplorer"},
            "folder": {"explorer", "fileexplorer"},
        }

        def launch_aliases(target: str) -> set[str]:
            key = app_key(target)
            aliases: set[str] = set()
            for name, allowed in categories.items():
                keys = {app_key(item) for item in allowed} | {app_key(name)}
                if key in keys:
                    aliases |= keys
            return aliases

        def bare_launch_request(target: str) -> bool:
            """Allow a short request that is just the app name.

            People often say "calculator" or "Chrome" instead of "open
            calculator". The old guard rejected exactly those requests even
            though the agent had picked the named app. Keep the guard for
            questions, calculations and unrelated actions.
            """
            if not target:
                return False
            target_tokens = set(re.findall(r"[a-z0-9+]+", target.lower()))
            alias_tokens = launch_aliases(target)
            named = bool((target_tokens | alias_tokens) & tokens)
            if not named:
                return False
            blocked = question_words | state_words | action_words | close_words
            if tokens & (blocked | negative_words):
                return False
            extra = tokens - target_tokens - alias_tokens - fillers
            return not extra

        def status_question() -> bool:
            state = tokens & state_words
            status = tokens & {
                "open", "closed", "running", "installed", "available", "working",
            }
            return bool(state and status)

        def target_allowed(target: str) -> bool:
            key = app_key(target)
            target_tokens = set(re.findall(r"[a-z0-9+]+", target.lower()))
            if target_tokens & tokens:
                return True
            if allowed_close_name and key == allowed_close_name:
                return True
            # Resolve aliases such as "calc" to the catalog name.
            resolved = find_applications(target, limit=1)
            if (
                allowed_close_name
                and resolved
                and resolved[0][1] >= 0.70
                and app_key(resolved[0][0].name) == allowed_close_name
            ):
                return True
            return any(
                name in tokens
                and (
                    key in {app_key(item) for item in allowed}
                    or bool(target_tokens & {item for item in allowed})
                )
                for name, allowed in categories.items()
            )

        def guard(tool: str, arguments: dict[str, Any]) -> str | None:
            target = str(arguments.get("name") or arguments.get("title") or "").strip()
            if tool == "launch":
                if not target:
                    return "Refused: no application was named."
                if status_question():
                    return "Refused: the user asked about an application, not to open it."
                if tokens & negative_words:
                    return "Refused: the request was negative."
                if close_intent and not open_intent:
                    return "Refused: the user asked to close something, not to open an app."
                if not open_intent and not bare_launch_request(target):
                    return "Refused: the user did not ask to open or switch to an application."
                if opened:
                    return "Refused: only one application may be opened per request."
                return None
            if tool in {"close_app", "close_window"}:
                if not close_intent:
                    return "Refused: the user did not ask to close an application."
                if closed:
                    return "Refused: only one application or window may be closed per request."
                if not target:
                    return "Refused: no application or window was named."
                if not target_allowed(target):
                    return f"Refused: '{target}' was not the application named by the user."
                return None
            return None

        def succeeded(tool: str, arguments: dict[str, Any]) -> None:
            nonlocal opened, closed
            if tool == "launch":
                opened += 1
            elif tool in {"close_app", "close_window"}:
                closed += 1

        return guard, succeeded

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
        if self._model is None:
            return Outcome(
                "none",
                "No language model is configured. Built-in commands still work; "
                "set a local or hosted model in Settings for free-form requests.",
            )
        try:
            guard, succeeded = self._tool_policy(transcript)
            result = run_agent(
                transcript,
                self._registry,
                self._model,
                max_steps=self._max_steps,
                stop_event=stop_event,
                instructions=self._instructions,
                tool_guard=guard,
                tool_succeeded=succeeded,
            )
        except Exception as exc:  # keep the worker alive when the model fails
            return Outcome("agent", f"error: {exc}")
        for step in result.history:
            self._log.record(step.tool, step.arguments, "agent", step.error or "ok")
        done = result.done or ""
        launches = [
            (index, step)
            for index, step in enumerate(result.history)
            if step.tool == "launch" and step.error is None and step.result
        ]
        if launches:
            last_index, last_launch = launches[-1]
            after = result.history[last_index + 1 :]
            meaningful_after = [
                step
                for step in after
                if step.error is None
                and step.tool not in {"find_apps", "list_windows", "read_controls"}
            ]
            if not meaningful_after:
                # A successful launch completes a one-shot voice request. Do
                # not let a small model turn it into a follow-up question or
                # apologize after an unnecessary extra lookup.
                opened = str(last_launch.result).removeprefix("started ").strip()
                done = f"Opened {opened}."
        closers = [
            (index, step)
            for index, step in enumerate(result.history)
            if step.tool in {"close_app", "close_window"}
            and step.error is None
            and step.result
        ]
        if closers:
            last_index, last_close = closers[-1]
            after = result.history[last_index + 1 :]
            meaningful_after = [
                step
                for step in after
                if step.error is None
                and step.tool not in {"find_apps", "list_windows", "read_controls"}
            ]
            if not meaningful_after:
                closed = str(last_close.result).removeprefix("closed ").strip()
                done = f"Closed {closed}."
        if not launches and re.search(r"\b(opened|launched)\b", done, re.IGNORECASE):
            done = "I could not open the requested application."
        if not closers and re.search(r"\b(closed|terminated)\b", done, re.IGNORECASE):
            done = "I could not close the requested application."
        return Outcome("agent", done, result)
