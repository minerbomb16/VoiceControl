"""The tools that voice commands and the agent share.

Each tool calls one method of the desktop backend, so the same registry works
with the real Windows desktop and with a fake one in tests.
"""

from __future__ import annotations

from typing import Any

from .actions.keys import to_key_string
from .commands import CommandSpec
from .tools import ToolRegistry


def build_registry(desktop: Any) -> ToolRegistry:
    """Create a registry of tools bound to ``desktop``."""
    registry = ToolRegistry()

    @registry.register(description="Set the master volume. Level is a percentage from 0 to 100.")
    def set_volume(level: int) -> str:
        if not 0 <= int(level) <= 100:
            raise ValueError("Volume must be between 0 and 100.")
        desktop.set_volume(int(level))
        return f"volume set to {int(level)} percent"

    @registry.register(description="Mute the sound.")
    def mute() -> str:
        desktop.set_muted(True)
        return "sound muted"

    @registry.register(description="Unmute the sound.")
    def unmute() -> str:
        desktop.set_muted(False)
        return "sound unmuted"

    @registry.register(description="Start a program by name, for example notepad or calculator.")
    def launch(name: str) -> str:
        name = name.strip()
        if not name:
            raise ValueError("No program name given.")
        desktop.launch(name)
        return f"started {name}"

    @registry.register(description=(
        "Press a key combination. Keys are names such as ctrl, shift, alt, enter, "
        "tab, f5 or a single letter. To type literal text use [\"type\", \"text\"]."
    ))
    def press_keys(keys: list[str]) -> str:
        key_string = to_key_string(list(keys))
        desktop.press(key_string)
        return "keys sent"

    @registry.register(description="Bring a window to the front. Title is part of the window title.")
    def focus_window(title: str) -> str:
        return f"focused {desktop.focus_window(title)}"

    @registry.register(description="List the visible windows with their titles.")
    def list_windows() -> list[dict[str, str]]:
        return desktop.list_windows()

    @registry.register(description=(
        "List the controls of a window: buttons, text fields and menus with their names. "
        "Use this before pressing a button, so the action does not depend on coordinates."
    ))
    def read_controls(title: str) -> list[dict[str, str]]:
        return desktop.read_controls(title)

    @registry.register(description="Activate a control of a window by its visible name, such as a button label.")
    def click_control(title: str, name: str) -> str:
        return f"clicked {desktop.invoke_control(title, name)}"

    @registry.register(description="Take a screenshot and save it. Returns the file path.")
    def screenshot(path: str = "screenshot.png") -> str:
        return desktop.screenshot(path)

    @registry.register(description="Click at screen coordinates. Use only when no control can be found.")
    def click(x: int, y: int) -> str:
        desktop.click(int(x), int(y))
        return f"clicked {x},{y}"

    @registry.register(description="Wait a number of seconds, to let an application react.")
    def wait(seconds: float) -> str:
        desktop.wait(seconds)
        return f"waited {seconds} seconds"

    return registry


def default_commands() -> list[CommandSpec]:
    """Phrases that are matched without the model."""
    return [
        CommandSpec(patterns=["mute", "mute the sound", "mute audio"], tool="mute"),
        CommandSpec(patterns=["unmute", "unmute the sound", "sound on"], tool="unmute"),
        CommandSpec(
            patterns=[
                "volume <level> percent", "volume <level>", "set volume to <level>",
                "set volume <level> percent",
            ],
            tool="set_volume",
            arguments={"level": int},
        ),
        CommandSpec(
            patterns=["open <name>", "launch <name>", "start <name>"],
            tool="launch",
            arguments={"name": str},
        ),
    ]
