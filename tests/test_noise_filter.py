from __future__ import annotations

import numpy as np

from voicescope.audio.engine import AudioEngine, _LiveState
from voicescope.audio.noise_filter import FRAME_SAMPLES, NoiseFilter
from voicescope.audio.segment import SpeechSegment
from voicescope.config import AudioConfig, NoiseConfig, VadConfig


def _noise(seconds: float = 2.0, amplitude: float = 0.0035) -> np.ndarray:
    rng = np.random.default_rng(7)
    return rng.normal(0.0, amplitude, int(16_000 * seconds)).astype(np.float32)


def _speech_like(seconds: float = 0.8) -> np.ndarray:
    sample = np.arange(int(16_000 * seconds), dtype=np.float32) / 16_000.0
    return (0.08 * np.sin(2 * np.pi * 220.0 * sample)).astype(np.float32)


def test_low_level_noise_is_gated_before_the_vad() -> None:
    gate = NoiseFilter(NoiseConfig())
    noise = _noise()

    for start in range(0, len(noise) - FRAME_SAMPLES, FRAME_SAMPLES):
        gate.process(noise[start : start + FRAME_SAMPLES])

    results = [
        gate.process(noise[start : start + FRAME_SAMPLES])
        for start in range(0, len(noise) - FRAME_SAMPLES, FRAME_SAMPLES)
    ]

    assert results
    assert sum(item.noise_like for item in results) / len(results) > 0.7


def test_clear_speech_is_not_gated() -> None:
    gate = NoiseFilter(NoiseConfig())
    speech = _speech_like()

    results = [
        gate.process(speech[start : start + FRAME_SAMPLES])
        for start in range(0, len(speech) - FRAME_SAMPLES, FRAME_SAMPLES)
    ]

    assert results
    assert sum(item.noise_like for item in results) <= 1


def test_segment_quality_rejects_noise_but_accepts_speech() -> None:
    gate = NoiseFilter(NoiseConfig())
    noise = _noise()

    for start in range(0, len(noise) - FRAME_SAMPLES, FRAME_SAMPLES):
        gate.process(noise[start : start + FRAME_SAMPLES])

    assert gate.segment_quality(noise[:8000]).ok is False
    assert gate.segment_quality(_speech_like()).ok is True


def test_spectral_reduction_lowers_steady_noise() -> None:
    gate = NoiseFilter(NoiseConfig(denoise_strength=0.8))
    noise = _noise()

    for start in range(0, len(noise) - FRAME_SAMPLES, FRAME_SAMPLES):
        gate.process(noise[start : start + FRAME_SAMPLES])

    cleaned = gate.denoise(noise[:16_000])

    assert cleaned.shape == noise[:16_000].shape
    original = float(np.sqrt(np.mean(np.square(noise[:16_000]))))
    reduced = float(np.sqrt(np.mean(np.square(cleaned))))
    assert reduced < original * 0.85


def test_highpass_removes_dc_offset() -> None:
    gate = NoiseFilter(NoiseConfig(highpass_hz=80))
    frame = np.full(FRAME_SAMPLES, 0.2, dtype=np.float32)

    outputs = [gate.process(frame).audio for _ in range(40)]

    assert abs(float(np.mean(outputs[-1]))) < 0.01


def test_engine_discards_noise_before_speaker_or_transcription() -> None:
    engine = AudioEngine(
        AudioConfig(),
        VadConfig(),
        noise=NoiseConfig(),
    )
    emitted: list[SpeechSegment] = []
    engine.segmentReady.connect(emitted.append)

    engine._live = _LiveState(key="segment-1")
    engine._finish_live_segment(SpeechSegment(_noise(0.5), 16_000))

    assert emitted == []

    engine._live = _LiveState(key="segment-2")
    engine._finish_live_segment(SpeechSegment(_speech_like(0.5), 16_000))

    assert len(emitted) == 1
    assert emitted[0].key == "segment-2"
