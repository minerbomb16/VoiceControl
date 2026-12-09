"""Tests for configuration loading, validation and persistence."""

from __future__ import annotations

import json

from voicescope.config import AppConfig


def test_defaults_are_sane() -> None:
    config = AppConfig()
    assert config.audio.sample_rate == 16_000
    assert config.noise.enabled is True
    assert config.noise.highpass_hz > 0
    assert config.vad.engine == "silero"
    assert config.vad.end_threshold <= config.vad.threshold
    assert config.transcription.language == "en"
    assert config.transcription.live_preview is True
    assert config.voice.enabled is False
    assert 0.2 <= config.voice.threshold <= 0.9
    assert config.overlay.enabled is True
    assert config.control.enabled is True


def test_invalid_values_are_clamped() -> None:
    config = AppConfig.from_dict(
        {
            "vad": {
                "engine": "magic",
                "threshold": 3.0,
                "end_threshold": 4.0,
                "min_speech_ms": -100,
                "min_silence_ms": 1,
                "pre_roll_ms": 999_999,
                "max_segment_ms": 10,
            },
            "transcription": {
                "model_size": "gigantic",
                "language": "klingon",
                "device": "gpu",
                "compute_type": "fp4",
                "partial_interval_ms": 1,
            },
            "voice": {
                "threshold": 7.0,
                "enrollment_seconds": 0.1,
                "final_highlight_ms": 10,
            },
            "audio": {"gain_db": 500},
            "noise": {
                "highpass_hz": 999,
                "gate_margin_db": -4,
                "absolute_floor_dbfs": -100,
                "denoise_strength": 4,
            },
        }
    )
    assert config.vad.engine == "silero"
    assert 0.05 <= config.vad.threshold <= 0.95
    assert config.vad.end_threshold <= config.vad.threshold
    assert config.vad.min_speech_ms >= 64
    assert 0 <= config.vad.pre_roll_ms <= 2_000
    assert config.vad.max_segment_ms > config.vad.min_segment_ms
    assert config.transcription.model_size == "small.en"
    assert config.transcription.language == "en"
    assert config.transcription.device == "cpu"
    assert config.transcription.compute_type == "int8"
    assert config.transcription.partial_interval_ms >= 300
    assert -24 <= config.audio.gain_db <= 24
    assert 0 <= config.noise.highpass_hz <= 300
    assert 0 <= config.noise.gate_margin_db <= 20
    assert -80 <= config.noise.absolute_floor_dbfs <= -20
    assert 0 <= config.noise.denoise_strength <= 1
    assert config.voice.threshold <= 0.9
    assert config.voice.enrollment_seconds >= 3.0
    assert config.voice.final_highlight_ms >= 500


def test_save_and_load_roundtrip(tmp_path) -> None:
    path = tmp_path / "config.json"
    config = AppConfig()
    config.audio.gain_db = 6.0
    config.vad.min_silence_ms = 1_100
    config.transcription.model_size = "small"
    config.transcription.live_preview = False
    config.voice.threshold = 0.55
    config.voice.final_highlight_ms = 900
    config.save(path)

    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["vad"]["min_silence_ms"] == 1_100
    assert "live_preview" in raw["transcription"]
    assert raw["voice"]["threshold"] == 0.55

    loaded = AppConfig.load(path)
    assert loaded.audio.gain_db == 6.0
    assert loaded.vad.min_silence_ms == 1_100
    assert loaded.transcription.model_size == "small"
    assert loaded.transcription.live_preview is False
    assert loaded.voice.threshold == 0.55
    assert loaded.voice.final_highlight_ms == 900


def test_unknown_keys_are_ignored(tmp_path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "vad": {"threshold": 0.6, "unknown": True},
                "samples_dir": "C:/old/recording/path",
                "wat": 1,
            }
        ),
        encoding="utf-8",
    )
    config = AppConfig.load(path)
    assert config.vad.threshold == 0.6
    assert not hasattr(config, "samples_dir")
