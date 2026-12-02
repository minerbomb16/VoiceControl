"""Small DSP helpers: dB conversion and resampling."""

from __future__ import annotations

import numpy as np

EPSILON = 1e-6


def to_mono(block: np.ndarray) -> np.ndarray:
    """Downmix an ``(frames, channels)`` block to mono float32."""
    data = np.asarray(block, dtype=np.float32)
    if data.ndim == 2:
        data = data.mean(axis=1)
    return np.ascontiguousarray(data, dtype=np.float32)


def db_to_gain(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def rms_dbfs(audio: np.ndarray) -> float:
    if audio.size == 0:
        return -120.0
    rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
    return float(20.0 * np.log10(max(rms, EPSILON)))


def peak_dbfs(audio: np.ndarray) -> float:
    if audio.size == 0:
        return -120.0
    peak = float(np.max(np.abs(audio)))
    return float(20.0 * np.log10(max(peak, EPSILON)))


class LinearResampler:
    """Streaming linear resampler.

    Only used when a device refuses to open at 16 kHz. Linear interpolation is
    plenty for speech band content and keeps NumPy as the only dependency.
    """

    def __init__(self, source_rate: int, target_rate: int) -> None:
        self.source_rate = source_rate
        self.target_rate = target_rate
        self.step = source_rate / float(target_rate)
        self._buffer = np.zeros(0, dtype=np.float32)
        self._next_pos = 0.0  # absolute position of next output sample
        self._buffer_start = 0  # absolute position of _buffer[0]

    def process(self, block: np.ndarray) -> np.ndarray:
        block = np.asarray(block, dtype=np.float32)
        if self.source_rate == self.target_rate:
            return block
        if block.size == 0:
            return np.zeros(0, dtype=np.float32)
        self._buffer = np.concatenate((self._buffer, block))
        buffer_end = self._buffer_start + len(self._buffer)
        if buffer_end - self._next_pos < self.step + 1:
            return np.zeros(0, dtype=np.float32)

        positions = np.arange(
            self._next_pos, buffer_end - 1.0, self.step, dtype=np.float64
        )
        if positions.size == 0:
            return np.zeros(0, dtype=np.float32)
        x = np.arange(self._buffer_start, buffer_end, dtype=np.float64)
        out = np.interp(positions, x, self._buffer).astype(np.float32)
        self._next_pos = positions[-1] + self.step

        # Drop samples that will never be interpolated again.
        drop = int(np.floor(self._next_pos)) - self._buffer_start
        if drop > 0:
            self._buffer = self._buffer[drop:]
            self._buffer_start += drop
        return out
