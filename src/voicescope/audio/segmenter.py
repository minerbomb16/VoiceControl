"""Frame-based speech segmentation state machine.

The segmenter is intentionally pure Python/NumPy: it gets one VAD probability
per audio frame and returns speech boundaries.  That makes the tricky part
(pre-roll, hangover, minimum/maximum length, hysteresis) easy to unit test
without a microphone.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from .segment import SpeechSegment


@dataclass(frozen=True)
class SegmenterParams:
    sample_rate: int = 16_000
    frame_samples: int = 512
    threshold: float = 0.50
    end_threshold: float = 0.35
    min_speech_ms: int = 250
    min_silence_ms: int = 800
    pre_roll_ms: int = 300
    tail_ms: int = 150
    min_segment_ms: int = 400
    max_segment_ms: int = 15_000

    @property
    def frame_ms(self) -> float:
        return self.frame_samples * 1000.0 / self.sample_rate


@dataclass
class SegmenterUpdate:
    started: bool = False
    finished: SpeechSegment | None = None
    discarded_ms: int = 0
    speech_active: bool = False


class SpeechSegmenter:
    """Collects audio while the VAD reports speech.

    States::

        idle --(speech >= min_speech_ms)--> active --(silence)--> idle
                                              |
                                              +--(max length)--> idle
    """

    def __init__(self, params: SegmenterParams) -> None:
        self.params = params
        self._onset_frames = max(
            1, math.ceil(params.min_speech_ms / max(params.frame_ms, 1e-6))
        )
        self._pre_frames = max(
            0, round(params.pre_roll_ms / max(params.frame_ms, 1e-6))
        )
        self._silence_frames = max(
            1, math.ceil(params.min_silence_ms / max(params.frame_ms, 1e-6))
        )
        self._history: deque[np.ndarray] = deque(
            maxlen=self._pre_frames + self._onset_frames + 2
        )
        self._active: list[np.ndarray] = []
        self._active_samples = 0
        self._last_voice_samples = 0
        self._onset_run = 0
        self._silence_run = 0
        self._in_speech = False
        self.last_discarded_ms = 0

    # ------------------------------------------------------------------ api
    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def reset(self) -> None:
        self._history.clear()
        self._clear_active()
        self._onset_run = 0
        self._silence_run = 0
        self._in_speech = False
        self.last_discarded_ms = 0

    def process(
        self, frame: np.ndarray, probability: float
    ) -> SegmenterUpdate:
        """Feed one frame; may start or finish a segment."""
        frame = np.ascontiguousarray(np.asarray(frame, dtype=np.float32))
        if frame.size != self.params.frame_samples:
            raise ValueError(
                f"Expected a frame of {self.params.frame_samples} samples, "
                f"got {frame.size}"
            )
        update = SegmenterUpdate()

        if not self._in_speech:
            self._history.append(frame)
            if probability >= self.params.threshold:
                self._onset_run += 1
            else:
                self._onset_run = 0

            if self._onset_run >= self._onset_frames:
                take = min(
                    len(self._history), self._pre_frames + self._onset_run
                )
                self._active = list(self._history)[-take:]
                self._active_samples = sum(len(f) for f in self._active)
                self._last_voice_samples = self._active_samples
                self._silence_run = 0
                self._onset_run = 0
                self._in_speech = True
                self._history.clear()
                update.started = True
            update.speech_active = self._in_speech
            return update

        # ---- active segment ------------------------------------------------
        self._active.append(frame)
        self._active_samples += frame.size
        if probability >= self.params.end_threshold:
            self._last_voice_samples = self._active_samples
            self._silence_run = 0
        else:
            self._silence_run += 1

        if self._silence_run >= self._silence_frames:
            update.finished = self._finalize("silence")
            update.discarded_ms = self.last_discarded_ms
            update.speech_active = False
            return update

        if self._active_samples >= self.params.max_segment_ms * self.params.sample_rate / 1000:
            # Keep a little context so continuous speech is not clipped at
            # the chunk boundary.
            seed = list(self._active[-self._pre_frames :]) if self._pre_frames else []
            update.finished = self._finalize("max_length")
            update.discarded_ms = self.last_discarded_ms
            self._history.extend(seed)
            if probability >= self.params.threshold:
                self._onset_run = self._onset_frames - 1
            update.speech_active = probability >= self.params.threshold
            return update

        update.speech_active = True
        return update

    def flush(self) -> SpeechSegment | None:
        """Finish the current segment (used when listening is stopped)."""
        if not self._in_speech:
            return None
        return self._finalize("flush")

    def active_audio(self) -> np.ndarray:
        """Snapshot of the speech collected so far (including pre-roll)."""
        if not self._active:
            return np.zeros(0, dtype=np.float32)
        return np.ascontiguousarray(np.concatenate(self._active), dtype=np.float32)

    def active_duration_s(self) -> float:
        return self._active_samples / float(self.params.sample_rate)

    # ------------------------------------------------------------- internals
    def _finalize(self, reason: str) -> SpeechSegment | None:
        audio = (
            np.concatenate(self._active)
            if self._active
            else np.zeros(0, dtype=np.float32)
        )
        tail = int(self.params.tail_ms * self.params.sample_rate / 1000)
        keep = min(len(audio), self._last_voice_samples + tail)
        audio = audio[:keep]
        self._clear_active()
        self._silence_run = 0
        self._in_speech = False
        self.last_discarded_ms = 0

        min_samples = int(self.params.min_segment_ms * self.params.sample_rate / 1000)
        if len(audio) < min_samples:
            self.last_discarded_ms = int(1000.0 * len(audio) / self.params.sample_rate)
            return None
        return SpeechSegment(
            audio=np.ascontiguousarray(audio, dtype=np.float32),
            sample_rate=self.params.sample_rate,
            reason=reason,
        )

    def _clear_active(self) -> None:
        self._active = []
        self._active_samples = 0
        self._last_voice_samples = 0
