"""Data model for captured speech segments.

Segments live only in memory long enough to produce text. They are never
written to disk.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from .dsp import peak_dbfs, rms_dbfs


@dataclass
class SpeechSegment:
    """A chunk of mono 16 kHz speech that has just been closed by the VAD."""

    audio: np.ndarray
    sample_rate: int
    reason: str = "silence"
    speaker_score: float | None = None
    speaker_matched: bool = True
    key: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @property
    def duration_s(self) -> float:
        return len(self.audio) / float(self.sample_rate)

    @property
    def rms_db(self) -> float:
        return rms_dbfs(self.audio)

    @property
    def peak_db(self) -> float:
        return peak_dbfs(self.audio)

    @property
    def display_time(self) -> str:
        return self.created_at.strftime("%H:%M:%S")


def make_segment(
    audio: np.ndarray,
    sample_rate: int,
    *,
    reason: str = "silence",
    speaker_score: float | None = None,
    speaker_matched: bool = True,
    key: str = "",
) -> SpeechSegment:
    audio = np.ascontiguousarray(np.asarray(audio, dtype=np.float32))
    return SpeechSegment(
        audio=audio,
        sample_rate=sample_rate,
        reason=reason,
        speaker_score=speaker_score,
        speaker_matched=speaker_matched,
        key=key,
    )
