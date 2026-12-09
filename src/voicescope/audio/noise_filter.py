"""Adaptive noise gate and lightweight spectral noise reduction.

This module runs before voice activity detection. It estimates the background
level, suppresses frames that are clearly below the speech gate and keeps a
noise spectrum for reducing steady background noise before speaker checking
and transcription. No audio is written anywhere.

The implementation uses NumPy only so it works on the same minimal runtime as
the rest of the audio pipeline.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from ..config import NoiseConfig
from .dsp import EPSILON, rms_dbfs

FRAME_SAMPLES = 512
FRAME_RATE = 16_000
FFT_SIZE = 512
HOP_SIZE = 256


@dataclass(frozen=True)
class FrameNoiseInfo:
    """Per-frame result of the noise gate."""

    audio: np.ndarray
    level_db: float
    noise_floor_db: float
    snr_db: float
    gate_threshold_db: float
    flatness: float
    noise_like: bool


@dataclass(frozen=True)
class SegmentQuality:
    """Quality estimate for a closed speech segment."""

    ok: bool
    snr_db: float
    speech_ratio: float
    peak_db: float
    flatness: float


class NoiseFilter:
    """High-pass, adaptive gate and spectral noise reduction."""

    def __init__(self, config: NoiseConfig | None = None) -> None:
        self.config = config or NoiseConfig()
        self._alpha = self._highpass_coefficient(self.config.highpass_hz)
        self._hp_prev_x = 0.0
        self._hp_prev_y = 0.0
        self._levels: deque[float] = deque(maxlen=160)  # about 5 seconds
        self._noise_floor_db = -70.0
        self._noise_spectrum: np.ndarray | None = None
        self._noise_frames = 0
        self._window = np.hanning(FFT_SIZE).astype(np.float32)

    # ------------------------------------------------------------------ api
    @property
    def noise_floor_db(self) -> float:
        return self._noise_floor_db

    def reset(self) -> None:
        self._hp_prev_x = 0.0
        self._hp_prev_y = 0.0
        self._levels.clear()
        self._noise_floor_db = -70.0
        self._noise_spectrum = None
        self._noise_frames = 0

    def process(self, frame: np.ndarray, *, speech_active: bool = False) -> FrameNoiseInfo:
        """Filter one 512-sample frame and classify it as noise or speech.

        ``speech_active`` should be true while the segmenter is already inside
        an utterance. In that state the gate never suppresses the VAD, so a
        pause in the middle of a sentence cannot cut the phrase.
        """
        data = np.ascontiguousarray(np.asarray(frame, dtype=np.float32))
        if data.size != FRAME_SAMPLES:
            raise ValueError(
                f"Expected a {FRAME_SAMPLES}-sample frame, got {data.size}"
            )
        clean = self._highpass(data)
        level = rms_dbfs(clean)
        self._levels.append(level)
        self._update_noise_floor()

        threshold = self._gate_threshold()
        snr = level - self._noise_floor_db
        flatness = _spectral_flatness(clean)
        noise_like = (
            level < threshold or flatness >= self.config.flatness_threshold
        ) and not speech_active
        # Clear speech should always reach the VAD, even when the measured
        # background level was temporarily learned too high. A loud broadband
        # frame still stays gated because its spectrum is flat.
        if (
            level >= self._speech_candidate_db()
            and flatness < self.config.flatness_threshold
        ):
            noise_like = False

        if noise_like:
            self._remember_noise(clean)
        return FrameNoiseInfo(
            audio=clean,
            level_db=level,
            noise_floor_db=self._noise_floor_db,
            snr_db=snr,
            gate_threshold_db=threshold,
            flatness=flatness,
            noise_like=noise_like,
        )

    def segment_quality(self, audio: np.ndarray) -> SegmentQuality:
        """Reject an obvious noise burst before speaker checking."""
        data = np.asarray(audio, dtype=np.float32).reshape(-1)
        if data.size < FRAME_SAMPLES:
            return SegmentQuality(False, 0.0, 0.0, rms_dbfs(data), 0.0)
        levels = _frame_levels(data)
        flatness = _segment_flatness(data)
        peak = float(np.percentile(levels, 90))
        snr = peak - self._noise_floor_db
        threshold = self._gate_threshold()
        ratio = float(np.mean(levels >= threshold))
        ok = (
            peak >= self.config.absolute_floor_dbfs
            and snr >= self.config.min_segment_snr_db
            and ratio >= 0.25
            # White noise has a nearly flat spectrum; voiced speech does not.
            # This catches a noise burst even before the floor has adapted.
            and flatness <= self.config.flatness_threshold
        )
        return SegmentQuality(ok, snr, ratio, peak, flatness)

    def denoise(self, audio: np.ndarray) -> np.ndarray:
        """Reduce steady background noise with a conservative spectral gate."""
        data = np.asarray(audio, dtype=np.float32).reshape(-1)
        if (
            not self.config.enabled
            or self.config.denoise_strength <= 0.0
            or self._noise_spectrum is None
            or self._noise_frames < 3
            or data.size < FFT_SIZE
        ):
            return data.copy()

        pad = FFT_SIZE // 2
        padded = np.pad(data, (pad, pad), mode="reflect")
        frame_count = 1 + (len(padded) - FFT_SIZE) // HOP_SIZE
        if frame_count < 1:
            return data.copy()

        frames = np.lib.stride_tricks.sliding_window_view(
            padded, FFT_SIZE
        )[::HOP_SIZE][:frame_count]
        windowed = frames * self._window
        spectrum = np.fft.rfft(windowed, n=FFT_SIZE, axis=1)
        magnitude = np.abs(spectrum)
        noise = self._noise_spectrum[: magnitude.shape[1]]
        # A conservative subtraction: keep speech harmonics and never mute a
        # whole bin. The floor prevents the characteristic "underwater" sound.
        gain = 1.0 - self.config.denoise_strength * np.minimum(
            noise[None, :] / (magnitude + EPSILON), 1.0
        )
        gain = np.clip(gain, 0.12, 1.0)
        cleaned_frames = np.fft.irfft(
            spectrum * gain, n=FFT_SIZE, axis=1
        ).astype(np.float32)
        cleaned_frames *= self._window

        output = np.zeros(len(padded), dtype=np.float32)
        weights = np.zeros(len(padded), dtype=np.float32)
        for index in range(frame_count):
            start = index * HOP_SIZE
            output[start : start + FFT_SIZE] += cleaned_frames[index]
            weights[start : start + FFT_SIZE] += self._window * self._window
        output /= np.maximum(weights, EPSILON)
        return np.ascontiguousarray(output[pad : pad + data.size])

    def describe(self) -> str:
        return (
            f"Noise filter active: gate {self._gate_threshold():.0f} dBFS, "
            f"noise floor {self._noise_floor_db:.0f} dBFS"
        )

    # ------------------------------------------------------------- internals
    @staticmethod
    def _highpass_coefficient(hz: int) -> float:
        if hz <= 0:
            return 0.0
        return float(math.exp(-2.0 * math.pi * hz / FRAME_RATE))

    def _highpass(self, frame: np.ndarray) -> np.ndarray:
        if self._alpha <= 0.0:
            return frame.copy()
        output = np.empty_like(frame, dtype=np.float32)
        previous_x = self._hp_prev_x
        previous_y = self._hp_prev_y
        alpha = self._alpha
        for index, value in enumerate(frame):
            current = float(value)
            y = alpha * (previous_y + current - previous_x)
            output[index] = y
            previous_x = current
            previous_y = y
        self._hp_prev_x = previous_x
        self._hp_prev_y = previous_y
        return output

    def _update_noise_floor(self) -> None:
        if len(self._levels) < 8:
            return
        observed = float(np.percentile(np.asarray(self._levels), 20))
        # Do not let a long utterance drag the floor above the configured
        # absolute gate. Below that point the estimate may still follow a very
        # quiet room.
        cap = self.config.absolute_floor_dbfs - 3.0
        self._noise_floor_db = min(observed, cap)

    def _gate_threshold(self) -> float:
        return max(
            self._noise_floor_db + self.config.gate_margin_db,
            self.config.absolute_floor_dbfs,
        )

    def _speech_candidate_db(self) -> float:
        # Frames this loud are passed to the VAD even if the adaptive floor
        # happened to be learned during speech (for example at start-up).
        return self.config.absolute_floor_dbfs + 12.0

    def _remember_noise(self, frame: np.ndarray) -> None:
        spectrum = np.abs(
            np.fft.rfft(frame * self._window, n=FFT_SIZE)
        ).astype(np.float32)
        if self._noise_spectrum is None:
            self._noise_spectrum = spectrum
        else:
            self._noise_spectrum = (
                0.95 * self._noise_spectrum + 0.05 * spectrum
            ).astype(np.float32)
        self._noise_frames += 1


def _spectral_flatness(frame: np.ndarray) -> float:
    """Ratio of geometric to arithmetic mean magnitude in the speech band."""
    window = np.hanning(FFT_SIZE).astype(np.float32)
    magnitude = np.abs(np.fft.rfft(frame * window, n=FFT_SIZE))
    magnitude = magnitude[2 : min(160, magnitude.size)]  # roughly 60-5000 Hz
    if magnitude.size == 0 or float(np.max(magnitude)) < EPSILON:
        return 0.0
    geometric = float(np.exp(np.mean(np.log(magnitude + EPSILON))))
    arithmetic = float(np.mean(magnitude))
    return geometric / max(arithmetic, EPSILON)


def _frame_levels(audio: np.ndarray) -> np.ndarray:
    if audio.size <= FRAME_SAMPLES:
        return np.asarray([rms_dbfs(audio)], dtype=np.float32)
    frame_count = 1 + (audio.size - FRAME_SAMPLES) // HOP_SIZE
    frames = np.lib.stride_tricks.sliding_window_view(
        audio, FRAME_SAMPLES
    )[::HOP_SIZE][:frame_count]
    rms = np.sqrt(np.mean(np.square(frames, dtype=np.float64), axis=1))
    return (20.0 * np.log10(np.maximum(rms, EPSILON))).astype(np.float32)


def _segment_flatness(audio: np.ndarray) -> float:
    if audio.size <= FRAME_SAMPLES:
        return _spectral_flatness(audio)
    frame_count = 1 + (audio.size - FRAME_SAMPLES) // HOP_SIZE
    frames = np.lib.stride_tricks.sliding_window_view(
        audio, FRAME_SAMPLES
    )[::HOP_SIZE][:frame_count]
    values = [
        _spectral_flatness(np.ascontiguousarray(frame))
        for frame in frames[: min(64, frame_count)]
    ]
    return float(np.median(values)) if values else 0.0
