"""Tests for the pure-Python VAD segmentation state machine."""

from __future__ import annotations

import numpy as np
import pytest

from voicescope.audio.segmenter import SegmenterParams, SpeechSegmenter

FRAME = 512
SR = 16_000


def make_frame(value: float) -> np.ndarray:
    return np.full(FRAME, value, dtype=np.float32)


def params(**overrides) -> SegmenterParams:
    base = dict(
        sample_rate=SR,
        frame_samples=FRAME,
        threshold=0.5,
        end_threshold=0.35,
        min_speech_ms=64,  # 2 frames
        min_silence_ms=96,  # 3 frames
        pre_roll_ms=64,  # 2 frames
        tail_ms=32,  # 1 frame
        min_segment_ms=100,
        max_segment_ms=5_000,
    )
    base.update(overrides)
    return SegmenterParams(**base)


def test_segment_starts_with_pre_roll_and_ends_after_silence() -> None:
    segmenter = SpeechSegmenter(params())
    updates = []

    # Five idle frames, ten speech frames, three silence frames.
    for index in range(5):
        updates.append(segmenter.process(make_frame(index / 1000), 0.0))
    for index in range(5, 15):
        updates.append(segmenter.process(make_frame(index / 1000), 0.9))
    for index in range(15, 18):
        updates.append(segmenter.process(make_frame(index / 1000), 0.0))

    started = [i for i, update in enumerate(updates) if update.started]
    assert started == [6]  # after two speech frames
    finished = [u.finished for u in updates if u.finished is not None]
    assert len(finished) == 1
    segment = finished[0]
    assert segment.reason == "silence"
    # 2 pre-roll + 10 speech + 1 tail frame
    assert len(segment.audio) == 13 * FRAME
    assert segment.audio[0] == pytest.approx(0.003)
    assert segment.sample_rate == SR
    assert segment.duration_s == pytest.approx(0.416)


def test_short_blip_does_not_start_segment() -> None:
    segmenter = SpeechSegmenter(params())
    results = [segmenter.process(make_frame(0.1), 0.9)]
    for _ in range(5):
        results.append(segmenter.process(make_frame(0.0), 0.0))
    assert not any(u.started for u in results)
    assert all(u.finished is None for u in results)
    assert not segmenter.in_speech


def test_max_length_splits_continuous_speech() -> None:
    segmenter = SpeechSegmenter(
        params(
            min_speech_ms=32,
            min_silence_ms=1_000,
            pre_roll_ms=0,
            tail_ms=0,
            min_segment_ms=100,
            max_segment_ms=128,
        )
    )
    finished = []
    for _ in range(10):
        update = segmenter.process(make_frame(0.2), 0.9)
        if update.finished is not None:
            finished.append(update.finished)
    assert finished
    assert finished[0].reason == "max_length"
    assert len(finished[0].audio) == 4 * FRAME


def test_end_threshold_hysteresis_keeps_weak_frames() -> None:
    segmenter = SpeechSegmenter(
        params(
            min_speech_ms=32,
            min_silence_ms=96,
            pre_roll_ms=0,
            tail_ms=0,
            min_segment_ms=100,
            max_segment_ms=5_000,
        )
    )
    finished = None
    for _ in range(5):
        segmenter.process(make_frame(0.2), 0.9)
    # Above end_threshold, below start threshold: still part of speech.
    for _ in range(3):
        update = segmenter.process(make_frame(0.1), 0.4)
        finished = update.finished or finished
    assert finished is None
    # Three truly silent frames end the segment.
    for index in range(3):
        update = segmenter.process(make_frame(0.0), 0.2)
        if index < 2:
            assert update.finished is None
        else:
            finished = update.finished
    assert finished is not None
    assert finished.reason == "silence"


def test_flush_returns_open_segment() -> None:
    segmenter = SpeechSegmenter(
        params(
            min_speech_ms=32,
            pre_roll_ms=0,
            tail_ms=0,
            max_segment_ms=5_000,
        )
    )
    for _ in range(5):
        segmenter.process(make_frame(0.3), 0.9)
    assert segmenter.in_speech
    segment = segmenter.flush()
    assert segment is not None
    assert segment.reason == "flush"
    assert len(segment.audio) == 5 * FRAME
    assert not segmenter.in_speech


def test_active_audio_snapshot_matches_segmenter_state() -> None:
    segmenter = SpeechSegmenter(
        params(min_speech_ms=32, min_silence_ms=96, pre_roll_ms=0, tail_ms=0)
    )
    for _ in range(4):
        segmenter.process(make_frame(0.2), 0.9)
    snapshot = segmenter.active_audio()
    assert len(snapshot) == 4 * FRAME
    assert segmenter.active_duration_s() == pytest.approx(4 * FRAME / SR)
    segment = segmenter.flush()
    assert segment is not None
    assert len(segment.audio) == 4 * FRAME


def test_too_short_segment_is_reported_as_discarded() -> None:
    segmenter = SpeechSegmenter(
        params(
            min_speech_ms=32,
            min_silence_ms=64,
            pre_roll_ms=0,
            tail_ms=0,
            min_segment_ms=1_000,
            max_segment_ms=5_000,
        )
    )
    segmenter.process(make_frame(0.2), 0.9)
    result = None
    for _ in range(2):
        result = segmenter.process(make_frame(0.0), 0.0)
    assert result is not None
    assert result.finished is None
    assert result.discarded_ms > 0
