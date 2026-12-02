"""Tests for the speaker profile and embedding helpers."""

from __future__ import annotations

import json

import numpy as np
import pytest

from voicescope import paths
from voicescope.audio.speaker import (
    SPEAKER_EMBEDDING_DIM,
    VoiceProfile,
    cosine_similarity,
    delete_profile,
)


def test_cosine_similarity() -> None:
    left = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    right = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    orthogonal = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    assert cosine_similarity(left, right) == pytest.approx(1.0)
    assert cosine_similarity(left, orthogonal) == pytest.approx(0.0)
    assert cosine_similarity(left, np.zeros(3)) == 0.0
    with pytest.raises(ValueError):
        cosine_similarity(left, np.ones(2))


def test_profile_roundtrip_contains_no_audio(tmp_path) -> None:
    path = tmp_path / "voice_profile.json"
    vector = np.linspace(-1.0, 1.0, SPEAKER_EMBEDDING_DIM, dtype=np.float32)
    vector /= np.linalg.norm(vector)
    profile = VoiceProfile(
        embedding=vector,
        created_at=np.datetime64("2026-01-02T03:04:05").astype("datetime64[s]").item(),
        sample_seconds=6.0,
    )
    profile.save(path)
    loaded = VoiceProfile.load(path)
    assert loaded is not None
    assert loaded.embedding.shape == (SPEAKER_EMBEDDING_DIM,)
    assert np.allclose(loaded.embedding, vector, atol=1e-5)
    assert loaded.sample_seconds == 6.0
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert "embedding" in payload
    # Only the numeric vector is persisted; there is no audio payload.
    assert set(payload).issubset(
        {"version", "model", "dimension", "created_at", "sample_seconds", "embedding"}
    )
    delete_profile(path)
    assert not path.exists()
    assert VoiceProfile.load(path) is None


def test_corrupt_profile_is_ignored(tmp_path) -> None:
    path = tmp_path / "voice_profile.json"
    path.write_text("{\"embedding\": [1, 2]}", encoding="utf-8")
    assert VoiceProfile.load(path) is None


@pytest.mark.skipif(
    not paths.SPEAKER_MODEL_PATH.exists(),
    reason="speaker model is not cached in this environment",
)
def test_embedder_returns_normalized_vector() -> None:
    from voicescope.audio.speaker import SpeakerEmbedder

    embedder = SpeakerEmbedder()
    rate = 16_000
    t = np.arange(rate * 2, dtype=np.float32) / rate
    audio = (0.2 * np.sin(2 * np.pi * 180 * t)).astype(np.float32)
    vector = embedder.embed(audio, rate)
    assert vector.shape == (SPEAKER_EMBEDDING_DIM,)
    assert np.linalg.norm(vector) == pytest.approx(1.0, abs=1e-4)
