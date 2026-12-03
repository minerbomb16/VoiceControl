"""Background worker that turns transcripts into actions.

The agent blocks for seconds while the model answers. This worker keeps that
work off the interface thread, in the same way as the audio and transcription
workers.

Results are delivered two ways: as the Qt signal ``finished`` for the
interface, and to an optional plain callback for tests and scripts.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QThread, pyqtSignal

from .commands import CommandRouter
from .control import Controller
from .tools import ToolRegistry

Callback = Callable[[str, str], None]


class ControlWorker(QThread):
    finished = pyqtSignal(str, str)  # source ("command" | "agent" | "none"), result text

    def __init__(
        self,
        registry: ToolRegistry,
        router: CommandRouter,
        model: Any,
        *,
        log_path: Path,
        max_steps: int = 15,
        on_result: Callback | None = None,
        instructions: str | None = None,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self._controller = Controller(registry, router, model, log_path=log_path, max_steps=max_steps,
                                      instructions=instructions)
        self._on_result = on_result
        self._queue: list[str] = []
        self._condition = threading.Condition()
        self._stop_event = threading.Event()
        self._shutdown = False

    def submit(self, transcript: str) -> None:
        with self._condition:
            self._queue.append(transcript)
            self._condition.notify()

    def abort(self) -> None:
        """Stop the agent before its next action."""
        with self._condition:
            self._stop_event.set()
            self._queue.clear()

    def shutdown(self) -> None:
        with self._condition:
            self._shutdown = True
            self._stop_event.set()
            self._queue.clear()
            self._condition.notify_all()
        if self.isRunning():
            if not self.wait(5000):
                self.terminate()
                self.wait(2000)

    def run(self) -> None:
        while True:
            with self._condition:
                while not self._queue and not self._shutdown:
                    self._condition.wait(0.1)
                if not self._queue:
                    break  # shutdown and nothing left to do
                transcript = self._queue.pop(0)
                # A new task starts with a clean abort flag. The lock is held
                # here, so an abort() can never be cleared by this reset.
                self._stop_event.clear()
            source, text = self._handle(transcript)
            self.finished.emit(source, text)
            if self._on_result is not None:
                self._on_result(source, text)

    def _handle(self, transcript: str) -> tuple[str, str]:
        try:
            outcome = self._controller.handle(transcript, stop_event=self._stop_event)
        except Exception as exc:  # never let one request end the worker
            return "agent", f"error: {exc}"
        return outcome.source, outcome.done
