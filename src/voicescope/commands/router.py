"""Match a transcript against fixed phrases and extract parameters."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Command:
    """A transcript resolved to a tool and its arguments."""

    tool: str
    arguments: dict[str, Any]
    pattern: str


@dataclass(frozen=True)
class CommandSpec:
    """One command: the phrases that trigger it and the tool they call."""

    patterns: list[str]
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)


class CommandRouter:
    """Find the command whose phrase matches a transcript."""

    def __init__(self) -> None:
        self._specs: list[tuple[re.Pattern[str], CommandSpec]] = []

    def add(self, spec: CommandSpec) -> None:
        for pattern in spec.patterns:
            self._specs.append((_compile(pattern), spec))

    def match(self, transcript: str) -> Command | None:
        text = " ".join(transcript.split()).strip(" .!?")
        if not text:
            return None
        for regex, spec in self._specs:
            found = regex.fullmatch(text)
            if found:
                values = {
                    key: _convert(value, spec.arguments.get(key))
                    for key, value in found.groupdict().items()
                }
                return Command(
                    tool=spec.tool,
                    arguments={**spec.arguments, **values},
                    pattern=found.re.pattern,
                )
        return None


def _convert(value: str, declared: Any) -> Any:
    """Convert a captured phrase parameter to its declared type."""
    cleaned = value.strip().replace("%", "").replace(",", "")
    if declared is int:
        return int(float(cleaned))
    if declared is float:
        return float(cleaned)
    return value


def _compile(pattern: str) -> re.Pattern[str]:
    """Turn ``volume <level> percent`` into a regular expression."""
    parts = []
    for token in pattern.split():
        if token.startswith("<") and token.endswith(">"):
            parts.append(f"(?P<{token[1:-1]}>\\S+)")
        else:
            parts.append(re.escape(token))
    return re.compile(" ".join(parts), re.IGNORECASE)
