from __future__ import annotations

from voicescope.tools import ToolRegistry
from voicescope.control_tools import build_registry, default_commands


class FakeDesktop:
    def __init__(self) -> None:
        self.volume = 50
        self.muted = False
        self.launches: list[str] = []
        self.closed_apps: list[str] = []
        self.closed_windows: list[str] = []
        self.keys: list[str] = []
        self.focused: list[str] = []

    def set_volume(self, level: int) -> None:
        self.volume = level

    def set_muted(self, muted: bool) -> None:
        self.muted = muted

    def launch(self, name: str) -> str:
        self.launches.append(name)
        return name

    def close_application(self, name: str) -> str:
        self.closed_apps.append(name)
        return name

    def close_window(self, title: str) -> str:
        self.closed_windows.append(title)
        return title

    def minimize_window(self, title: str) -> str:
        return title

    def press(self, key_string: str) -> None:
        self.keys.append(key_string)

    def focus_window(self, title: str) -> str:
        self.focused.append(title)
        return title


def test_registry_offers_the_core_tools() -> None:
    registry = build_registry(FakeDesktop())

    names = {tool.name for tool in registry}

    assert {"set_volume", "mute", "unmute", "launch", "close_app", "press_keys", "focus_window"} <= names


def test_set_volume_tool_sets_the_level() -> None:
    desktop = FakeDesktop()
    registry = build_registry(desktop)

    registry.call("set_volume", {"level": 40})

    assert desktop.volume == 40


def test_mute_tools_change_the_mute_state() -> None:
    desktop = FakeDesktop()
    registry = build_registry(desktop)

    registry.call("mute", {})
    assert desktop.muted is True
    registry.call("unmute", {})
    assert desktop.muted is False


def test_launch_tool_starts_a_program() -> None:
    desktop = FakeDesktop()
    registry = build_registry(desktop)

    registry.call("launch", {"name": "notepad"})

    assert desktop.launches == ["notepad"]


def test_press_keys_tool_sends_a_combination() -> None:
    desktop = FakeDesktop()
    registry = build_registry(desktop)

    registry.call("press_keys", {"keys": ["ctrl", "s"]})

    assert desktop.keys == ["^s"]


def test_press_keys_tool_cannot_be_misused_to_type_commands() -> None:
    """``type`` sends literal text; reserved characters are escaped."""
    desktop = FakeDesktop()
    registry = build_registry(desktop)

    registry.call("press_keys", {"keys": ["type", "a{ENTER}b"]})

    assert desktop.keys == ["a{{}ENTER{}}b"]


def test_focus_window_tool_brings_a_window_to_front() -> None:
    desktop = FakeDesktop()
    registry = build_registry(desktop)

    registry.call("focus_window", {"title": "Notepad"})

    assert desktop.focused == ["Notepad"]


def test_close_app_tool_closes_by_name() -> None:
    desktop = FakeDesktop()
    registry = build_registry(desktop)

    registry.call("close_app", {"name": "calculator"})

    assert desktop.closed_apps == ["calculator"]


def test_default_commands_match_the_core_tools() -> None:
    from voicescope.commands import CommandRouter

    router = CommandRouter()
    for spec in default_commands():
        router.add(spec)

    assert router.match("mute").tool == "mute"
    assert router.match("unmute").tool == "unmute"
    assert router.match("unmute volume").tool == "unmute"
    assert router.match("turn the volume back on").tool == "unmute"
    assert router.match("mute the volume").tool == "mute"
    assert router.match("volume off").tool == "mute"
    assert router.match("set the volume to 50%").arguments == {"level": 50}
    assert router.match("set the volume to 50 percent").arguments == {"level": 50}
    assert router.match("volume 40 percent").arguments == {"level": 40}


def test_every_default_command_names_a_tool_in_the_registry() -> None:
    registry = build_registry(FakeDesktop())

    for spec in default_commands():
        assert spec.tool in registry, f"command targets unknown tool '{spec.tool}'"
