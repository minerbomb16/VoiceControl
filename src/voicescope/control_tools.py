"""The tools that voice commands and the agent share.

Each tool calls one method of the desktop backend, so the same registry works
with the real Windows desktop and with a fake one in tests.
"""

from __future__ import annotations

from typing import Any

from .actions.apps import find_applications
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

    @registry.register(description=(
        "List installed applications that match a name. This only searches; it "
        "does not launch anything. After a match, call launch with the installed "
        "name. Set refresh=true after installing a new app."
    ))
    def find_apps(
        query: str = "",
        limit: int = 10,
        refresh: bool = False,
        q: str = "",
    ) -> dict[str, Any]:
        query = query or q
        matches = find_applications(query, limit=int(limit), refresh=bool(refresh))
        if not matches and not refresh:
            # The catalog may predate a just-installed application.
            matches = find_applications(query, limit=int(limit), refresh=True)
        return {
            "matches": [
                {
                    "name": entry.name,
                    "source": entry.source,
                    "score": round(score, 2),
                }
                for entry, score in matches
            ],
            "note": "Search only; nothing was launched. Use launch with a name from matches.",
        }

    @registry.register(description=(
        "Open an installed application by name. This searches the live installed-app "
        "catalog itself, so pass the spoken name even if it may be approximate or "
        "mistranscribed. If the app is already running, its existing window is focused "
        "instead of opening a second instance. Use this as the first action for requests "
        "like 'open ...'; call find_apps only when launch reports that nothing matched."
    ))
    def launch(name: str) -> str:
        name = name.strip()
        if not name:
            raise ValueError("No program name given.")
        started = desktop.launch(name)
        return f"started {started or name}"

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
    def screenshot(path: str = "") -> str:
        if path:
            return desktop.screenshot(path)
        from datetime import datetime

        from . import paths

        folder = paths.DATA_DIR / "screenshots"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"screenshot_{datetime.now().strftime('%Y%m%d-%H%M%S')}.png"
        return desktop.screenshot(str(target))

    @registry.register(description="Click at screen coordinates. Use only when no control can be found.")
    def click(x: int, y: int) -> str:
        desktop.click(int(x), int(y))
        return f"clicked {x},{y}"

    @registry.register(description="Wait a number of seconds, to let an application react.")
    def wait(seconds: float) -> str:
        desktop.wait(seconds)
        return f"waited {seconds} seconds"

    @registry.register(description="Minimize a window by part of its title.")
    def minimize_window(title: str) -> str:
        return f"minimized {desktop.minimize_window(title)}"

    @registry.register(description=(
        "Close an application by name, for example 'calculator', 'notepad' or "
        "'chrome'. Matches running windows and their process names."
    ))
    def close_app(name: str) -> str:
        return f"closed {desktop.close_application(name)}"

    @registry.register(description="Type literal text into the currently focused control.")
    def type_text(text: str) -> str:
        desktop.press(to_key_string(["type", text]))
        return f"typed {len(text)} characters"

    return registry


def default_commands() -> list[CommandSpec]:
    """Phrases that are matched without the model."""
    return [
        CommandSpec(
            patterns=[
                "mute", "mute volume", "mute the volume", "mute sound",
                "mute the sound", "mute audio", "mute the audio", "silence",
                "turn off the sound", "turn off sound", "turn the volume off",
                "turn volume off", "volume off", "sound off", "audio off",
                "disable sound", "disable the sound",
            ],
            tool="mute",
        ),
        CommandSpec(
            patterns=[
                "unmute", "unmute volume", "unmute the volume",
                "unmute sound", "unmute the sound", "unmute audio",
                "unmute the audio", "un mute", "un mute volume",
                "sound on", "turn on the sound", "turn on sound",
                "turn the volume on", "turn volume on",
                "turn the volume back on", "turn volume back on",
                "restore sound", "restore the sound", "restore volume",
                "volume on", "audio on", "enable sound", "enable the sound",
            ],
            tool="unmute",
        ),
        CommandSpec(
            patterns=[
                "volume <level> percent", "volume <level>",
                "set volume to <level>", "set volume to <level> percent",
                "set volume <level>", "set volume <level> percent",
                "set volume at <level>", "set the volume to <level>",
                "set the volume to <level> percent", "set the volume <level>",
                "set the volume at <level>", "change volume to <level>",
                "change volume <level>", "change the volume to <level>",
                "change the volume <level>", "volume to <level>",
                "make the volume <level>", "make volume <level>",
            ],
            tool="set_volume",
            arguments={"level": int},
        ),
        CommandSpec(
            patterns=["list windows", "show windows", "show window list"],
            tool="list_windows",
        ),
        CommandSpec(
            patterns=["take a screenshot", "take screenshot", "screenshot"],
            tool="screenshot",
        ),
        CommandSpec(
            patterns=["minimize <title> window", "minimize window <title>"],
            tool="minimize_window",
            arguments={"title": str},
        ),
        CommandSpec(
            patterns=["focus <title> window", "switch to <title>"],
            tool="focus_window",
            arguments={"title": str},
        ),
        CommandSpec(patterns=["next window"], tool="press_keys", arguments={"keys": ["alt", "tab"]}),
        CommandSpec(patterns=["show the desktop", "show desktop"], tool="press_keys",
                    arguments={"keys": ["win", "d"]}),
    ]
