"""Shared test isolation.

The application keeps its real state in ``%APPDATA%/VoiceScope``. Tests must
never touch that directory: closing a ``MainWindow`` saves the configuration,
so without this redirect a UI test would overwrite the user's settings.
"""

from __future__ import annotations

import pytest

from voicescope import paths


@pytest.fixture(autouse=True)
def isolate_app_paths(tmp_path, monkeypatch):
    data_dir = tmp_path / "VoiceScope"
    models_dir = data_dir / "models"
    logs_dir = data_dir / "logs"
    data_dir.mkdir()
    models_dir.mkdir()
    logs_dir.mkdir()

    monkeypatch.setattr(paths, "DATA_DIR", data_dir)
    monkeypatch.setattr(paths, "CONFIG_PATH", data_dir / "config.json")
    monkeypatch.setattr(paths, "VOICE_PROFILE_PATH", data_dir / "voice_profile.json")
    monkeypatch.setattr(paths, "MODELS_DIR", models_dir)
    monkeypatch.setattr(paths, "LOGS_DIR", logs_dir)
    monkeypatch.setattr(paths, "SILERO_MODEL_PATH", models_dir / "silero_vad.onnx")
    monkeypatch.setattr(
        paths, "SPEAKER_MODEL_PATH", models_dir / "speaker_embedding.onnx"
    )
    yield data_dir
