from __future__ import annotations

import json

from voicescope.config import AppConfig, ControlConfig


def test_control_defaults_are_enabled_and_local_first() -> None:
    config = ControlConfig()

    assert config.enabled is True
    assert config.local_url == "http://localhost:11434/v1"
    assert config.local_model == ""
    assert control_order(config) == "local"


def control_order(config: ControlConfig) -> str:
    return "local" if config.prefer_local else "hosted"


def test_control_section_survives_save_and_load(tmp_path) -> None:
    path = tmp_path / "config.json"
    config = AppConfig()
    config.control.enabled = True
    config.control.local_model = "qwen3-vl"
    config.control.hosted_model = "vendor/model"
    config.save(path)

    loaded = AppConfig.load(path)

    assert loaded.control.enabled is True
    assert loaded.control.local_model == "qwen3-vl"
    assert loaded.control.hosted_model == "vendor/model"


def test_old_config_file_without_control_section_still_loads(tmp_path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"theme": "dark", "max_history": 50}), encoding="utf-8")

    loaded = AppConfig.load(path)

    assert loaded.control.enabled is True
    assert loaded.max_history == 50


def test_api_key_is_never_written_to_the_config_file(tmp_path) -> None:
    path = tmp_path / "config.json"
    config = AppConfig()
    config.control.enabled = True
    config.save(path)

    raw = path.read_text(encoding="utf-8")

    assert "api_key" not in json.loads(raw)["control"]
    assert "API_KEY" not in raw
