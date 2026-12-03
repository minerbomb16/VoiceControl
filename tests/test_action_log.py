from __future__ import annotations

import json
from pathlib import Path

from voicescope.actions.log import ActionLog


def _log(tmp_path: Path) -> tuple[ActionLog, Path]:
    path = tmp_path / "actions.jsonl"
    return ActionLog(path), path


def test_log_records_tool_arguments_path_and_result(tmp_path: Path) -> None:
    log, path = _log(tmp_path)

    log.record("set_volume", {"level": 40}, "direct", "ok")

    entry = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert entry["tool"] == "set_volume"
    assert entry["arguments"] == {"level": 40}
    assert entry["path"] == "direct"
    assert entry["ok"] is True
    assert entry["error"] is None
    assert entry["timestamp"].endswith("Z")


def test_log_records_a_failed_action(tmp_path: Path) -> None:
    log, path = _log(tmp_path)

    log.record("click", {"x": 10}, "coordinates", "button not found")

    entry = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert entry["ok"] is False
    assert entry["error"] == "button not found"


def test_log_appends_one_line_per_action(tmp_path: Path) -> None:
    log, path = _log(tmp_path)

    log.record("first", {}, "direct", "ok")
    log.record("second", {}, "accessibility", "ok")

    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["tool"] for line in lines] == ["first", "second"]


def test_log_never_stores_text_entered_by_the_user(tmp_path: Path) -> None:
    """Typed text can contain passwords, so only its length is kept."""
    log, path = _log(tmp_path)

    log.record("type_text", {"text": "hunter2"}, "direct", "ok")

    entry = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert entry["arguments"] == {"text": "(7 characters, not stored)"}
    assert "hunter2" not in path.read_text(encoding="utf-8")
