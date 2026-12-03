from __future__ import annotations

import pytest

from voicescope.actions.executor import ActionExecutor


class FakeDesktop:
    """Stands in for the Windows desktop. Records what it was asked to do."""

    def __init__(self, volume: int = 50) -> None:
        self.volume = volume
        self.launches: list[str] = []
        self.keys: list[str] = []

    def set_volume(self, level: int) -> None:
        self.volume = level

    def launch(self, name: str) -> None:
        self.launches.append(name)

    def press(self, key: str) -> None:
        self.keys.append(key)


@pytest.fixture
def desktop() -> FakeDesktop:
    return FakeDesktop()


def test_volume_tool_changes_the_volume(desktop: FakeDesktop) -> None:
    executor = ActionExecutor(desktop)

    executor.run("set_volume", {"level": 40})

    assert desktop.volume == 40


def test_launch_tool_starts_a_program(desktop: FakeDesktop) -> None:
    executor = ActionExecutor(desktop)

    executor.run("launch", {"name": "notepad"})

    assert desktop.launches == ["notepad"]


def test_key_tool_presses_keys(desktop: FakeDesktop) -> None:
    executor = ActionExecutor(desktop)

    executor.run("press_keys", {"keys": ["ctrl", "s"]})

    assert desktop.keys == ["ctrl+s"]


def test_executor_rejects_a_volume_outside_0_to_100(desktop: FakeDesktop) -> None:
    executor = ActionExecutor(desktop)

    with pytest.raises(ValueError, match="between 0 and 100"):
        executor.run("set_volume", {"level": 150})

    assert desktop.volume == 50


def test_executor_rejects_an_unknown_action(desktop: FakeDesktop) -> None:
    executor = ActionExecutor(desktop)

    with pytest.raises(KeyError, match="unknown_action"):
        executor.run("unknown_action", {})
