"""Append-only record of every action the app performed.

One JSON object per line. Typed text is never stored, because it can contain
passwords: only its length is kept.
"""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Arguments that may contain secrets and are stored as a length only.
_PRIVATE_ARGUMENTS = frozenset({"text", "password", "secret", "token"})


class ActionLog:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()

    def record(
        self,
        tool: str,
        arguments: dict[str, Any],
        path: str,
        result: str,
        *,
        provider: str | None = None,
    ) -> None:
        """Append one action. ``result`` is ``"ok"`` or an error description."""
        entry = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "tool": tool,
            "arguments": self._redact(arguments),
            "path": path,
            "ok": result == "ok",
            "error": None if result == "ok" else result,
            "provider": provider,
        }
        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

    @staticmethod
    def _redact(arguments: dict[str, Any]) -> dict[str, Any]:
        return {
            key: (f"({len(str(value))} characters, not stored)"
                  if key in _PRIVATE_ARGUMENTS and value not in (None, "")
                  else value)
            for key, value in arguments.items()
        }
