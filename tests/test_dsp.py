"""Tests for DSP helpers, WAV I/O and the energy VAD fallback."""

from __future__ import annotations

import numpy as np
import pytest

from voicescope.audio.dsp import (
    LinearResampler,
    db_to_gain,
    peak_dbfs,
    rms_dbfs,
)
from voicescope.audio.vad import EnergyVad


def sine(seconds: float, rate: int, frequency: float = 440.0, amplitude: float = 0.5):
    t = np.arange(int(seconds * rate), dtype=np.float32) / rate
    return (amplitude * np.sin(2 * np.pi * frequency * t)).astype(np.float32)


def test_db_helpers() -> None:
    assert db_to_gain(0) == pytest.approx(1.0)
    assert db_to_gain(6.0) == pytest.approx(1.995, rel=1e-3)
    assert rms_dbfs(np.zeros(100, dtype=np.float32)) == pytest.approx(-120.0)
    assert peak_dbfs(np.zeros(100, dtype=np.float32)) == pytest.approx(-120.0)
    signal = sine(0.5, 16_000, amplitude=0.5)
    assert rms_dbfs(signal) == pytest.approx(-9.03, abs=0.1)
    assert peak_dbfs(signal) == pytest.approx(-6.02, abs=0.1)


def test_streaming_resampler_length_and_shape() -> None:
    rate_in, rate_out = 48_000, 16_000
    source = sine(1.0, rate_in)
    resampler = LinearResampler(rate_in, rate_out)
    out = []
    for start in range(0, len(source), 1024):
        out.append(resampler.process(source[start : start + 1024]))
    result = np.concatenate(out)
    assert abs(len(result) - 16_000) <= 8
    assert rms_dbfs(result) == pytest.approx(-9.03, abs=0.3)


def test_energy_vad_separates_silence_from_speech() -> None:
    vad = EnergyVad(threshold_db=-38.0)
    silence = np.zeros(512, dtype=np.float32)
    speech = sine(512 / 16_000, 16_000, amplitude=0.5)
    quiet = [vad.process(silence) for _ in range(20)]
    loud = [vad.process(speech) for _ in range(5)]
    assert max(quiet) < 0.2
    assert min(loud) > 0.9
