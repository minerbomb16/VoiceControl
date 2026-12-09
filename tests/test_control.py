from __future__ import annotations

import json
from pathlib import Path

from voicescope.agent import AgentResult
from voicescope.commands import CommandRouter, CommandSpec
from voicescope.control import Controller
from voicescope.tools import ToolRegistry


def _setup(tmp_path: Path, turns: list[dict]) -> tuple[Controller, list[str]]:
    registry = ToolRegistry()
    calls: list[str] = []

    @registry.register(description="Set the master volume.")
    def set_volume(level: int) -> str:
        calls.append(f"volume={level}")
        return "ok"

    @registry.register(description="Mute the sound.")
    def mute() -> str:
        calls.append("mute")
        return "ok"

    router = CommandRouter()
    router.add(CommandSpec(patterns=["mute"], tool="mute"))
    router.add(CommandSpec(patterns=["volume <level> percent"], tool="set_volume", arguments={"level": int}))

    class ScriptedModel:
        def respond(self, request: dict) -> dict:
            return turns.pop(0)

    controller = Controller(registry, router, ScriptedModel(), log_path=tmp_path / "actions.jsonl")
    return controller, calls


def test_close_action_reports_completion_even_if_model_asks_follow_up(tmp_path: Path) -> None:
    registry = ToolRegistry()
    calls: list[str] = []

    @registry.register(description="Close an application.")
    def close_app(name: str) -> str:
        calls.append(name)
        return f"closed {name}"

    class Model:
        def respond(self, request: dict) -> dict:
            if not any(message.get("role") == "tool" for message in request["messages"]):
                return {"tool": "close_app", "arguments": {"name": "calculator"}}
            return {"done": "Do you want anything else?"}

    router = CommandRouter()
    controller = Controller(
        registry, router, Model(), log_path=tmp_path / "actions.jsonl"
    )

    outcome = controller.handle("close calculator")

    assert calls == ["calculator"]
    assert outcome.done == "Closed calculator."


def test_agent_cannot_close_unrequested_apps(tmp_path: Path) -> None:
    calls: list[str] = []
    registry = ToolRegistry()

    @registry.register(description="Close an app.")
    def close_app(name: str) -> str:
        calls.append(name)
        return f"closed {name}"

    class Model:
        def __init__(self) -> None:
            self.turn = 0

        def respond(self, request: dict) -> dict:
            self.turn += 1
            if self.turn == 1:
                return {"tool": "close_app", "arguments": {"name": "calculator"}}
            if self.turn == 2:
                return {"tool": "close_app", "arguments": {"name": "Notepad++"}}
            return {"done": "Closed both apps."}

    controller = Controller(
        registry, CommandRouter(), Model(), log_path=tmp_path / "actions.jsonl"
    )

    outcome = controller.handle("close calculator")

    assert calls == ["calculator"]
    assert outcome.done == "Closed calculator."


def test_agent_cannot_launch_app_when_user_asked_for_calculation(tmp_path: Path) -> None:
    calls: list[str] = []
    registry = ToolRegistry()

    @registry.register(description="Open an app.")
    def launch(name: str) -> str:
        calls.append(name)
        return f"started {name}"

    class Model:
        def __init__(self) -> None:
            self.turn = 0

        def respond(self, request: dict) -> dict:
            self.turn += 1
            if self.turn == 1:
                return {"tool": "launch", "arguments": {"name": "calculator"}}
            return {"done": "Opened calculator."}

    controller = Controller(
        registry, CommandRouter(), Model(), log_path=tmp_path / "actions.jsonl"
    )

    outcome = controller.handle("add 2 numbers in calculator")

    assert calls == []
    assert outcome.done == "I could not open the requested application."


def test_agent_opens_app_when_user_says_only_the_app_name(tmp_path: Path) -> None:
    calls: list[str] = []
    registry = ToolRegistry()

    @registry.register(description="Open an app.")
    def launch(name: str) -> str:
        calls.append(name)
        return f"started {name}"

    class Model:
        def __init__(self) -> None:
            self.turn = 0

        def respond(self, request: dict) -> dict:
            self.turn += 1
            if self.turn == 1:
                return {"tool": "launch", "arguments": {"name": "calculator"}}
            return {"done": "Opened calculator."}

    controller = Controller(
        registry, CommandRouter(), Model(), log_path=tmp_path / "actions.jsonl"
    )

    outcome = controller.handle("calculator")

    assert calls == ["calculator"]
    assert outcome.done == "Opened calculator."


def test_agent_opens_app_on_an_opening_verb(tmp_path: Path) -> None:
    calls: list[str] = []
    registry = ToolRegistry()

    @registry.register(description="Open an app.")
    def launch(name: str) -> str:
        calls.append(name)
        return f"started {name}"

    class Model:
        def __init__(self) -> None:
            self.turn = 0

        def respond(self, request: dict) -> dict:
            self.turn += 1
            if self.turn == 1:
                return {"tool": "launch", "arguments": {"name": "calculator"}}
            return {"done": "Opened calculator."}

    controller = Controller(
        registry, CommandRouter(), Model(), log_path=tmp_path / "actions.jsonl"
    )

    outcome = controller.handle("opening calculator")

    assert calls == ["calculator"]
    assert outcome.done == "Opened calculator."


def test_agent_does_not_launch_when_asked_about_an_app(tmp_path: Path) -> None:
    calls: list[str] = []
    registry = ToolRegistry()

    @registry.register(description="Open an app.")
    def launch(name: str) -> str:
        calls.append(name)
        return f"started {name}"

    class Model:
        def __init__(self) -> None:
            self.turn = 0

        def respond(self, request: dict) -> dict:
            self.turn += 1
            if self.turn == 1:
                return {"tool": "launch", "arguments": {"name": "calculator"}}
            return {"done": "Opened calculator."}

    controller = Controller(
        registry, CommandRouter(), Model(), log_path=tmp_path / "actions.jsonl"
    )

    outcome = controller.handle("is calculator open")

    assert calls == []
    assert outcome.done == "I could not open the requested application."


def test_agent_opens_only_one_application_per_request(tmp_path: Path) -> None:
    calls: list[str] = []
    registry = ToolRegistry()

    @registry.register(description="Open an app.")
    def launch(name: str) -> str:
        calls.append(name)
        return f"started {name}"

    class Model:
        def __init__(self) -> None:
            self.turn = 0

        def respond(self, request: dict) -> dict:
            self.turn += 1
            if self.turn == 1:
                return {"tool": "launch", "arguments": {"name": "chrome"}}
            if self.turn == 2:
                return {"tool": "launch", "arguments": {"name": "edge"}}
            return {"done": "Opened chrome."}

    controller = Controller(
        registry, CommandRouter(), Model(), log_path=tmp_path / "actions.jsonl"
    )

    outcome = controller.handle("open chrome browser")

    assert calls == ["chrome"]
    assert outcome.done == "Opened chrome."


def test_unknown_text_without_a_model_does_not_crash(tmp_path: Path) -> None:
    registry = ToolRegistry()

    @registry.register(description="Mute the sound.")
    def mute() -> str:
        return "ok"

    router = CommandRouter()
    router.add(CommandSpec(patterns=["mute"], tool="mute"))
    controller = Controller(registry, router, None, log_path=tmp_path / "actions.jsonl")

    known = controller.handle("mute")
    unknown = controller.handle("please do something clever")

    assert known.source == "command"
    assert unknown.source == "none"
    assert "No language model" in unknown.done


def test_known_command_runs_without_the_model(tmp_path: Path) -> None:
    controller, calls = _setup(tmp_path, [])

    outcome = controller.handle("mute")

    assert calls == ["mute"]
    assert outcome.source == "command"
    assert outcome.done == "ok"


def test_unknown_text_is_sent_to_the_agent(tmp_path: Path) -> None:
    controller, calls = _setup(tmp_path, [
        {"tool": "set_volume", "arguments": {"level": 25}},
        {"done": "Volume set to 25."},
    ])

    outcome = controller.handle("make it a bit quieter please")

    assert calls == ["volume=25"]
    assert outcome.source == "agent"
    assert outcome.done == "Volume set to 25."


def test_every_action_is_written_to_the_log(tmp_path: Path) -> None:
    controller, _ = _setup(tmp_path, [{"done": "Nothing to do."}])

    controller.handle("mute")
    controller.handle("do nothing")

    lines = (tmp_path / "actions.jsonl").read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines]
    assert [entry["tool"] for entry in entries] == ["mute"]


def test_agent_actions_are_written_to_the_log(tmp_path: Path) -> None:
    controller, _ = _setup(tmp_path, [
        {"tool": "set_volume", "arguments": {"level": 25}},
        {"done": "Volume set to 25."},
    ])

    controller.handle("make it a bit quieter please")

    entries = [json.loads(line)
               for line in (tmp_path / "actions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(entry["tool"], entry["path"], entry["ok"]) for entry in entries] == [
        ("set_volume", "agent", True)
    ]


def test_failed_agent_actions_are_logged_as_errors(tmp_path: Path) -> None:
    controller, _ = _setup(tmp_path, [
        {"tool": "no_such_tool", "arguments": {}},
        {"done": "I cannot do that."},
    ])

    controller.handle("do something impossible")

    entries = [json.loads(line)
               for line in (tmp_path / "actions.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(entries) == 1
    assert entries[0]["ok"] is False
    assert "Unknown tool" in entries[0]["error"]


def test_empty_transcript_does_nothing(tmp_path: Path) -> None:
    controller, calls = _setup(tmp_path, [])

    outcome = controller.handle("   ")

    assert calls == []
    assert outcome.source == "none"
    assert outcome.done == ""
