from __future__ import annotations

import pytest

from voicescope.commands import Command, CommandRouter, CommandSpec


def _router() -> tuple[CommandRouter, list[str]]:
    done: list[str] = []

    def volume(level: int) -> str:
        done.append(f"volume={level}")
        return "ok"

    def mute() -> str:
        done.append("mute")
        return "ok"

    router = CommandRouter()
    router.add(CommandSpec(patterns=["volume <level> percent", "set volume to <level>"],
                           tool="set_volume", arguments={"level": int}))
    router.add(CommandSpec(patterns=["mute"], tool="mute"))
    return router, done


def test_router_matches_a_phrase_without_parameters() -> None:
    router, _ = _router()

    command = router.match("mute")

    assert command is not None
    assert command.tool == "mute"
    assert command.arguments == {}


def test_router_matches_a_phrase_with_a_number() -> None:
    router, _ = _router()

    command = router.match("volume 40 percent")

    assert command is not None
    assert command.tool == "set_volume"
    assert command.arguments == {"level": 40}


def test_router_ignores_case_and_extra_spaces() -> None:
    router, _ = _router()

    assert router.match("  MUTE  ") is not None
    assert router.match("Volume   40 PERCENT") is not None


def test_router_returns_none_for_unknown_text() -> None:
    router, _ = _router()

    assert router.match("open my budget spreadsheet") is None


def test_router_uses_the_first_matching_pattern() -> None:
    router, _ = _router()

    command = router.match("set volume to 40")

    assert command is not None
    assert command.tool == "set_volume"
    assert command.arguments == {"level": 40}
