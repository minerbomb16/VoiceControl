"""Background workers for speaker embedding."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal

from ..audio.speaker import SpeakerEmbedder, SpeakerError, cosine_similarity


class EmbeddingWorker(QThread):
    """Compute an embedding from an in-memory voice sample.

    The sample is discarded when the thread ends; only the embedding (or a
    similarity score) is emitted.
    """

    embeddingReady = pyqtSignal(object)  # np.ndarray
    similarityReady = pyqtSignal(float)
    failed = pyqtSignal(str)
    status = pyqtSignal(str)

    def __init__(
        self,
        audio: np.ndarray,
        sample_rate: int,
        *,
        reference: np.ndarray | None = None,
        model_path: Path | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._audio = np.ascontiguousarray(audio, dtype=np.float32)
        self._sample_rate = sample_rate
        self._reference = (
            np.asarray(reference, dtype=np.float32)
            if reference is not None
            else None
        )
        self._model_path = model_path

    def run(self) -> None:
        def progress(done: int, total: int) -> None:
            if total:
                self.status.emit(f"Downloading speaker model: {done * 100 // total}%")

        try:
            embedder = SpeakerEmbedder(self._model_path, progress=progress)
            self.status.emit("Analyzing voice signature…")
            vector = embedder.embed(self._audio, self._sample_rate)
            if self._reference is not None:
                self.similarityReady.emit(
                    cosine_similarity(self._reference, vector)
                )
            else:
                self.embeddingReady.emit(vector)
        except SpeakerError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # keep unexpected backend errors visible
            self.failed.emit(f"Voice analysis failed: {exc}")
        finally:
            self._audio = np.zeros(0, dtype=np.float32)
