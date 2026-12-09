"""End to end: transcript in, action out, through the real main window.

The desktop and the model are replaced with fakes. Everything else is the
real code path: handoff, command layer, worker and result display.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QApplication


@pytest.fixture()
def app():
    return QApplication.instance() or QApplication([])


class FakeDesktop:
    def __init__(self) -> None:
        self.volume = 50
        self.keys: list[str] = []

    def set_volume(self, level: int) -> None:
        self.volume = level

    def set_muted(self, muted: bool) -> None:
        self.muted = muted

    def press(self, key_string: str) -> None:
        self.keys.append(key_string)


class FakeModel:
    """Presses Ctrl+S once, then reports that it is done."""

    def __init__(self) -> None:
        self.requests: list[dict] = []

    def respond(self, request: dict) -> dict:
        self.requests.append(request)
        if len(self.requests) == 1:
            return {"tool": "press_keys", "arguments": {"keys": ["ctrl", "s"]}}
        return {"done": "Saved the file."}


class NeverDoneModel:
    """Asks for a key press on every turn and never finishes."""

    def respond(self, request: dict) -> dict:
        return {"tool": "press_keys", "arguments": {"keys": ["ctrl", "s"]}}


def _window_with_fakes(app, desktop: FakeDesktop, model: FakeModel):
    """Build the real window, then attach a worker that uses the fakes."""
    from voicescope import paths
    from voicescope.commands import CommandRouter
    from voicescope.config import AppConfig
    from voicescope.control_tools import build_registry, default_commands
    from voicescope.control_worker import ControlWorker
    from voicescope.ui.main_window import MainWindow

    config = AppConfig()  # control is off in the test so nothing real starts
    config.control.enabled = False
    window = MainWindow(config)
    router = CommandRouter()
    for spec in default_commands():
        router.add(spec)
    worker = ControlWorker(
        build_registry(desktop), router, model, log_path=paths.DATA_DIR / "actions.jsonl"
    )
    worker.finished.connect(window._on_control_result)
    worker.start()
    window._control_worker = worker
    return window


def _close(window) -> None:
    """Stop the worker first, then close the window."""
    if window._control_worker is not None:
        window._control_worker.shutdown()
        window._control_worker = None
    window.close()


def test_a_spoken_command_sets_the_volume(app) -> None:
    desktop = FakeDesktop()
    window = _window_with_fakes(app, desktop, FakeModel())

    window._handoff_text("volume 40 percent", SimpleNamespace(duration_s=1.0))
    time.sleep(0.3)

    assert desktop.volume == 40
    _close(window)


def test_unknown_text_reaches_the_agent(app) -> None:
    desktop = FakeDesktop()
    model = FakeModel()
    window = _window_with_fakes(app, desktop, model)

    window._handoff_text("please save this file", SimpleNamespace(duration_s=1.0))
    time.sleep(0.3)

    assert desktop.keys == ["^s"]
    assert len(model.requests) >= 1
    _close(window)


def test_control_can_be_stopped_from_the_window(app) -> None:
    desktop = FakeDesktop()
    window = _window_with_fakes(app, desktop, NeverDoneModel())

    window._handoff_text("keep pressing", SimpleNamespace(duration_s=1.0))
    window.abort_control()
    time.sleep(0.3)

    assert desktop.keys == []
    _close(window)


def test_app_starts_when_control_is_enabled(app) -> None:
    """Control on must not prevent the window from opening."""
    from voicescope.config import AppConfig
    from voicescope.ui.main_window import MainWindow

    config = AppConfig()
    config.control.enabled = True
    config.control.local_model = ""

    window = MainWindow(config)  # must not raise

    try:
        assert window is not None
    finally:
        if window._control_worker is not None:
            window._control_worker.shutdown()
            window._control_worker = None
        window.close()
