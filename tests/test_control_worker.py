from __future__ import annotations

import time
from pathlib import Path

from voicescope.commands import CommandRouter, CommandSpec
from voicescope.control_tools import build_registry
from voicescope.control_worker import ControlWorker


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


class SlowModel:
    """Answers only after a delay, like a real model."""

    def __init__(self, delay: float = 0.05) -> None:
        self._delay = delay
        self.calls = 0

    def respond(self, request: dict) -> dict:
        self.calls += 1
        time.sleep(self._delay)
        return {"done": "Done."}


class EndlessModel:
    """Asks for a key press on every turn and never finishes."""

    def __init__(self) -> None:
        self.calls = 0

    def respond(self, request: dict) -> dict:
        self.calls += 1
        return {"tool": "press_keys", "arguments": {"keys": ["ctrl", "s"]}}


class Recorder:
    """Collects outcomes in the worker thread, without the Qt event loop."""

    def __init__(self) -> None:
        self.outcomes: list[tuple[str, str]] = []
        self._done = __import__("threading").Event()

    def record(self, source: str, text: str) -> None:
        self.outcomes.append((source, text))
        self._done.set()

    def wait(self, timeout: float = 5.0) -> bool:
        return self._done.wait(timeout)


def _worker(tmp_path: Path, model, desktop, recorder: Recorder) -> ControlWorker:
    return ControlWorker(
        build_registry(desktop), CommandRouter(), model, log_path=tmp_path / "actions.jsonl",
        on_result=recorder.record,
    )


def test_worker_processes_a_request_in_the_background(tmp_path: Path) -> None:
    desktop = FakeDesktop()
    recorder = Recorder()
    worker = _worker(tmp_path, SlowModel(), desktop, recorder)

    worker.start()
    worker.submit("do something slow")
    delivered = recorder.wait()

    worker.shutdown()
    assert delivered is True
    assert recorder.outcomes == [("agent", "Done.")]


def test_worker_reports_a_command_without_calling_the_model(tmp_path: Path) -> None:
    desktop = FakeDesktop()
    recorder = Recorder()
    worker = _worker(tmp_path, SlowModel(), desktop, recorder)
    worker._controller._router.add(CommandSpec(patterns=["volume <level> percent"],
                                               tool="set_volume", arguments={"level": int}))

    worker.start()
    worker.submit("volume 40 percent")
    recorder.wait()
    worker.shutdown()

    assert desktop.volume == 40
    assert recorder.outcomes == [("command", "volume set to 40 percent")]


def test_worker_stops_the_agent_when_aborted(tmp_path: Path) -> None:
    desktop = FakeDesktop()
    endless = EndlessModel()
    recorder = Recorder()
    worker = _worker(tmp_path, endless, desktop, recorder)

    worker.start()
    worker.submit("keep going")
    worker.abort()  # set before the worker picks the task up
    recorder.wait()
    worker.shutdown()

    assert desktop.keys == []
    assert endless.calls == 0


def test_worker_processes_requests_in_order(tmp_path: Path) -> None:
    desktop = FakeDesktop()
    recorder = Recorder()
    worker = _worker(tmp_path, SlowModel(), desktop, recorder)

    worker.start()
    worker.submit("first")
    worker.submit("second")
    time.sleep(0.4)
    worker.shutdown()

    assert len(recorder.outcomes) == 2
