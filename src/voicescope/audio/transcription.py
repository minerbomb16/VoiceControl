"""Background Whisper transcription with live partial results.

Partial requests are coalesced per utterance: if the model is slower than the
microphone, only the newest snapshot is transcribed. The final request has
priority and uses the full utterance.
"""

from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal

from .. import paths
from ..config import TranscriptionConfig

log = logging.getLogger(__name__)

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")


@dataclass(frozen=True)
class _Job:
    key: str
    seq: int
    audio: np.ndarray | None
    sample_rate: int
    final: bool
    config: TranscriptionConfig


class LiveTranscriptionService(QThread):
    """Single worker that serves live partials and final transcripts."""

    partial = pyqtSignal(str, int, str)  # key, seq, text
    final = pyqtSignal(str, str)  # key, text
    failed = pyqtSignal(str, str)  # key, message
    status = pyqtSignal(str)
    modelReady = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._condition = threading.Condition()
        self._finals: deque[_Job] = deque()
        self._partials: "OrderedDict[str, _Job]" = OrderedDict()
        self._warmups: deque[TranscriptionConfig] = deque()
        self._finalized_keys: set[str] = set()
        self._shutdown = False
        self._model = None
        self._model_key: tuple[str, str, str] | None = None
        self._partial_model = None
        self._partial_model_key: tuple[str, str, str] | None = None
        self._model_label = ""

    # ------------------------------------------------------------------ api
    def submit_partial(
        self,
        key: str,
        seq: int,
        audio: np.ndarray,
        sample_rate: int,
        config: TranscriptionConfig,
    ) -> None:
        if not config.enabled or not config.live_preview:
            return
        job = _Job(
            key=key,
            seq=seq,
            audio=np.ascontiguousarray(audio, dtype=np.float32),
            sample_rate=sample_rate,
            final=False,
            config=_snapshot(config),
        )
        with self._condition:
            if key in self._finalized_keys:
                return
            self._partials[key] = job
            self._condition.notify()

    def submit_final(
        self,
        key: str,
        audio: np.ndarray,
        sample_rate: int,
        config: TranscriptionConfig,
    ) -> None:
        if not config.enabled:
            return
        with self._condition:
            if key in self._finalized_keys:
                return
            self._finalized_keys.add(key)
            # Drop previews for all utterances; the final transcript is what
            # matters and stale partials only delay the queue.
            self._partials.clear()
            while len(self._finals) >= 3:
                self._finals.popleft()
            self._finals.append(
                _Job(
                    key=key,
                    seq=0,
                    audio=np.ascontiguousarray(audio, dtype=np.float32),
                    sample_rate=sample_rate,
                    final=True,
                    config=_snapshot(config),
                )
            )
            self._condition.notify()

    def reset_queue(self) -> None:
        """Discard queued work when a new listening session starts."""
        with self._condition:
            self._partials.clear()
            self._finals.clear()
            self._warmups.clear()
            self._finalized_keys.clear()

    def cancel(self, key: str) -> None:
        with self._condition:
            self._partials.pop(key, None)

    def preload(self, config: TranscriptionConfig) -> None:
        if not config.enabled:
            return
        with self._condition:
            self._warmups.append(_snapshot(config))
            self._condition.notify()

    def shutdown(self) -> None:
        with self._condition:
            self._shutdown = True
            self._condition.notify_all()
        if self.isRunning():
            if not self.wait(6000):
                log.warning("Transcription thread did not stop — interrupting.")
                self.terminate()
                self.wait(2000)

    @property
    def model_label(self) -> str:
        return self._model_label

    # ------------------------------------------------------------------- run
    def run(self) -> None:
        while True:
            with self._condition:
                job: _Job | None = None
                warmup: TranscriptionConfig | None = None
                if self._finals:
                    job = self._finals.popleft()
                elif self._partials:
                    _, job = self._partials.popitem(last=False)
                elif self._warmups:
                    warmup = self._warmups.popleft()
                elif self._shutdown:
                    break
                else:
                    self._condition.wait(0.1)
            if warmup is not None:
                try:
                    self._ensure_model(warmup)
                    self._ensure_partial_model(warmup)
                    self.modelReady.emit(self._model_label)
                except Exception as exc:
                    log.exception("Could not load the Whisper model")
                    self.failed.emit("__warmup__", _friendly_error(exc))
                continue
            if job is None:
                continue
            try:
                if job.final:
                    self._transcribe(job, partial=False)
                else:
                    self._transcribe(job, partial=True)
            except Exception as exc:
                log.exception("Transcription error")
                self.failed.emit(job.key, _friendly_error(exc))

    # ------------------------------------------------------------- internals
    def _ensure_model(self, config: TranscriptionConfig):
        key = (config.model_size, config.device, config.compute_type)
        if self._model is not None and self._model_key == key:
            return self._model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "faster-whisper is not installed. Run `uv sync` in the project directory."
            ) from exc

        size_mb = {
            "tiny": 75,
            "base": 145,
            "small": 460,
            "medium": 1_500,
            "large-v3": 3_100,
        }.get(config.model_size, 0)
        self.status.emit(
            f"Loading Whisper model “{config.model_size}” "
            f"({config.device.upper()}, {config.compute_type})…"
            + (f" First run downloads about {size_mb} MB." if size_mb else "")
        )

        download_root = paths.MODELS_DIR / "whisper"
        download_root.mkdir(parents=True, exist_ok=True)
        try:
            model = WhisperModel(
                config.model_size,
                device=config.device,
                compute_type=config.compute_type,
                download_root=str(download_root),
                cpu_threads=0,
                num_workers=1,
            )
        except Exception:
            if config.device != "cpu":
                self.status.emit(
                    "Could not start the model on GPU — switching to CPU."
                )
                model = WhisperModel(
                    config.model_size,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(download_root),
                    cpu_threads=0,
                    num_workers=1,
                )
                key = (config.model_size, "cpu", "int8")
            else:
                raise

        self._model = model
        self._model_key = key
        self._model_label = f"Whisper {config.model_size} · {key[1]}"
        self.status.emit(f"Model ready: {self._model_label}")
        self.modelReady.emit(self._model_label)
        return model

    def _ensure_partial_model(self, config: TranscriptionConfig):
        """Load a smaller model for live previews; finals use the main model."""
        if config.partial_model_size == config.model_size:
            return self._ensure_model(config)
        key = (
            config.partial_model_size,
            config.device,
            config.compute_type,
        )
        if self._partial_model is not None and self._partial_model_key == key:
            return self._partial_model
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "faster-whisper is not installed. Run `uv sync` in the project directory."
            ) from exc

        download_root = paths.MODELS_DIR / "whisper"
        download_root.mkdir(parents=True, exist_ok=True)
        self.status.emit(
            f"Loading live preview model “{config.partial_model_size}” "
            f"({config.device.upper()}, {config.compute_type})…"
        )
        try:
            model = WhisperModel(
                config.partial_model_size,
                device=config.device,
                compute_type=config.compute_type,
                download_root=str(download_root),
                cpu_threads=0,
                num_workers=1,
            )
        except Exception:
            if config.device != "cpu":
                self.status.emit(
                    "Could not start the live model on GPU — switching to CPU."
                )
                model = WhisperModel(
                    config.partial_model_size,
                    device="cpu",
                    compute_type="int8",
                    download_root=str(download_root),
                    cpu_threads=0,
                    num_workers=1,
                )
                key = (config.partial_model_size, "cpu", "int8")
            else:
                raise
        self._partial_model = model
        self._partial_model_key = key
        self.status.emit(
            f"Live preview ready: Whisper {config.partial_model_size}"
        )
        return model

    def _transcribe(self, job: _Job, *, partial: bool) -> None:
        assert job.audio is not None
        if job.audio.size < int(0.15 * job.sample_rate):
            if job.final:
                self.final.emit(job.key, "")
            return
        model = (
            self._ensure_partial_model(job.config)
            if partial
            else self._ensure_model(job.config)
        )
        audio = job.audio
        if job.sample_rate != 16_000:
            target = max(1, int(audio.size * 16_000 / job.sample_rate))
            audio = np.interp(
                np.linspace(0, audio.size - 1, target, dtype=np.float64),
                np.arange(audio.size),
                audio,
            ).astype(np.float32)
        language = None if job.config.language == "auto" else job.config.language
        with self._condition:
            if job.key in self._finalized_keys and not job.final:
                return
        segments, _info = model.transcribe(
            audio,
            language=language,
            beam_size=1 if partial else job.config.beam_size,
            vad_filter=False,
            condition_on_previous_text=False,
            without_timestamps=True,
            hotwords=job.config.hotwords or None,
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if partial:
            with self._condition:
                if job.key in self._finalized_keys:
                    return
            self.partial.emit(job.key, job.seq, text)
        else:
            self.final.emit(job.key, text)


def _snapshot(config: TranscriptionConfig) -> TranscriptionConfig:
    return TranscriptionConfig(
        enabled=config.enabled,
        model_size=config.model_size,
        partial_model_size=config.partial_model_size,
        language=config.language,
        device=config.device,
        compute_type=config.compute_type,
        beam_size=config.beam_size,
        live_preview=config.live_preview,
        partial_interval_ms=config.partial_interval_ms,
        hotwords=config.hotwords,
    )


def _friendly_error(exc: Exception) -> str:
    message = str(exc)
    lowered = message.lower()
    if "connection" in lowered or "download" in lowered or "huggingface" in lowered:
        return (
            "Could not download the Whisper model. Check your internet connection "
            f"and try again.\n\n{message}"
        )
    if "cublas" in lowered or "cuda" in lowered:
        return (
            "The model requires CUDA libraries that are not installed. "
            f"Set the device to CPU in Settings → Transcription.\n\n{message}"
        )
    return f"Transcription error: {message}"
