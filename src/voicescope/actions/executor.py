"""Execute an action through a desktop backend.

The backend is passed in, so the logic can be tested without a real desktop.
On Windows the backend talks to the operating system; in tests it is a fake.
"""

from __future__ import annotations

from typing import Any


class ActionExecutor:
    """Validate arguments and forward an action to the desktop backend."""

    def __init__(self, desktop: Any) -> None:
        self._desktop = desktop

    def run(self, action: str, arguments: dict[str, Any]) -> str:
        handler = getattr(self, f"_do_{action}", None)
        if handler is None or not action.startswith("_") and action not in _ACTIONS:
            raise KeyError(f"Unknown action '{action}'.")
        return handler(**arguments)

    def _do_set_volume(self, level: int) -> str:
        if not 0 <= int(level) <= 100:
            raise ValueError("Volume must be between 0 and 100.")
        self._desktop.set_volume(level)
        return f"volume {level}"

    def _do_launch(self, name: str) -> str:
        self._desktop.launch(name)
        return f"launched {name}"

    def _do_press_keys(self, keys: list[str]) -> str:
        self._desktop.press("+".join(keys))
        return f"pressed {'+'.join(keys)}"


_ACTIONS = frozenset({"set_volume", "launch", "press_keys"})
