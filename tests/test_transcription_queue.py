from __future__ import annotations

import numpy as np

from voicescope.audio.transcription import LiveTranscriptionService
from voicescope.config import TranscriptionConfig


def _config() -> TranscriptionConfig:
    config = TranscriptionConfig()
    config.model_size = "small.en"
    config.partial_model_size = "base.en"
    return config


def test_reset_queue_drops_old_work_and_allows_reused_segment_keys() -> None:
    service = LiveTranscriptionService()
    config = _config()

    service.submit_final("segment-1", np.zeros(8_000, dtype=np.float32), 16_000, config)
    service.submit_partial("segment-2", 1, np.zeros(8_000, dtype=np.float32), 16_000, config)

    service.reset_queue()

    assert not service._finals
    assert not service._partials
    assert not service._finalized_keys

    # A new listening session starts its segment names again at segment-1.
    service.submit_final("segment-1", np.zeros(8_000, dtype=np.float32), 16_000, config)
    assert len(service._finals) == 1


def test_final_transcript_clears_previews_and_limits_backlog() -> None:
    service = LiveTranscriptionService()
    config = _config()

    for index in range(5):
        service.submit_partial(
            f"segment-{index}", 1, np.zeros(8_000, dtype=np.float32), 16_000, config
        )
        service.submit_final(
            f"segment-{index}", np.zeros(8_000, dtype=np.float32), 16_000, config
        )

    assert not service._partials
    assert len(service._finals) == 3
