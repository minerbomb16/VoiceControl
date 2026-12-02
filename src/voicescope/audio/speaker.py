"""Speaker embeddings and the enrolled voice profile.

The enrolled profile contains **only a normalized embedding vector** — never
the raw recording. It is used to decide whether a speech segment belongs to
the user or to somebody else in the room.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np

from .. import paths
from ..net import DownloadError, download_file

log = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], None] | None

SPEAKER_SAMPLE_RATE = 16_000
SPEAKER_EMBEDDING_DIM = 256
SPEAKER_MODEL_NAME = "wespeaker-voxceleb-resnet34-LM"
SPEAKER_MODEL_URLS = (
    "https://huggingface.co/hbredin/wespeaker-voxceleb-resnet34-LM/resolve/main/speaker-embedding.onnx",
    "https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/main/wespeaker_en_voxceleb_resnet34.onnx",
)


class SpeakerError(RuntimeError):
    """Raised when the speaker model cannot be prepared or used."""


def ensure_speaker_model(
    path: Path | None = None,
    progress: ProgressCallback = None,
) -> Path:
    """Return the cached speaker model, downloading it once if needed."""
    path = Path(path) if path else paths.SPEAKER_MODEL_PATH
    if path.exists() and path.stat().st_size > 20_000_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for url in SPEAKER_MODEL_URLS:
        try:
            download_file(url, path, progress=progress, timeout=120.0)
            if path.stat().st_size < 20_000_000:
                raise SpeakerError("The downloaded speaker model is incomplete.")
            log.info("Downloaded speaker model to %s", path)
            return path
        except (DownloadError, OSError, SpeakerError) as exc:
            errors.append(str(exc))
            log.warning("Could not download speaker model from %s: %s", url, exc)
    raise SpeakerError(
        "Could not download the speaker recognition model. "
        "Check your internet connection or disable voice filtering.\n" + "\n".join(errors)
    )


class SpeakerEmbedder:
    """WeSpeaker ResNet34 ONNX with Kaldi-compatible 80-bin fbank features."""

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        auto_download: bool = True,
        progress: ProgressCallback = None,
    ) -> None:
        try:
            import onnxruntime as ort
        except ImportError as exc:  # pragma: no cover - declared dependency
            raise SpeakerError("Brak pakietu onnxruntime. Uruchom `uv sync`.") from exc
        try:
            import kaldi_native_fbank as knf
        except ImportError as exc:  # pragma: no cover - declared dependency
            raise SpeakerError(
                "Brak pakietu kaldi-native-fbank. Uruchom `uv sync`."
            ) from exc

        path = Path(model_path) if model_path else paths.SPEAKER_MODEL_PATH
        if not path.exists():
            if not auto_download:
                raise SpeakerError(f"Speaker model not found: {path}")
            path = ensure_speaker_model(path, progress=progress)

        options = ort.SessionOptions()
        options.log_severity_level = 3
        options.intra_op_num_threads = 2
        try:
            self._session = ort.InferenceSession(
                str(path),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:
            raise SpeakerError(f"Could not load speaker model: {exc}") from exc
        self.model_path = path
        self._input_name = self._session.get_inputs()[0].name
        self._output_name = self._session.get_outputs()[0].name
        self._knf = knf
        self._fbank_options = self._make_fbank_options()

    @staticmethod
    def _make_fbank_options():
        import kaldi_native_fbank as knf

        opts = knf.FbankOptions()
        opts.frame_opts.samp_freq = SPEAKER_SAMPLE_RATE
        opts.frame_opts.dither = 0.0
        opts.frame_opts.snip_edges = True
        opts.frame_opts.frame_length_ms = 25.0
        opts.frame_opts.frame_shift_ms = 10.0
        opts.frame_opts.window_type = "hamming"
        opts.frame_opts.remove_dc_offset = True
        opts.frame_opts.preemph_coeff = 0.97
        opts.mel_opts.num_bins = 80
        opts.mel_opts.low_freq = 20.0
        opts.mel_opts.high_freq = 0.0
        opts.use_energy = False
        opts.use_log_fbank = True
        return opts

    def fbank(self, audio: np.ndarray) -> np.ndarray:
        data = np.asarray(audio, dtype=np.float32).reshape(-1)
        if data.size < SPEAKER_SAMPLE_RATE // 4:
            raise SpeakerError("Voice sample is too short for analysis.")
        extractor = self._knf.OnlineFbank(self._fbank_options)
        extractor.accept_waveform(
            SPEAKER_SAMPLE_RATE, (np.clip(data, -1.0, 1.0) * 32768.0).tolist()
        )
        extractor.input_finished()
        frames = np.stack(
            [
                np.asarray(extractor.get_frame(i), dtype=np.float32)
                for i in range(extractor.num_frames_ready)
            ]
        )
        # WeSpeaker/pyannote inference mean-normalizes fbank per utterance.
        return frames - frames.mean(axis=0, keepdims=True)

    def embed(self, audio: np.ndarray, sample_rate: int = SPEAKER_SAMPLE_RATE) -> np.ndarray:
        data = np.asarray(audio, dtype=np.float32).reshape(-1)
        if sample_rate != SPEAKER_SAMPLE_RATE and data.size:
            target = max(1, int(data.size * SPEAKER_SAMPLE_RATE / sample_rate))
            data = np.interp(
                np.linspace(0, data.size - 1, target, dtype=np.float64),
                np.arange(data.size),
                data,
            ).astype(np.float32)
        features = self.fbank(data)
        try:
            output = self._session.run(
                [self._output_name], {self._input_name: features[None, ...]}
            )[0]
        except Exception as exc:
            raise SpeakerError(f"Voice analysis failed: {exc}") from exc
        vector = np.asarray(output, dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(vector))
        if norm < 1e-8:
            raise SpeakerError("The speaker model returned an empty embedding.")
        return (vector / norm).astype(np.float32)


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two embedding vectors."""
    left = np.asarray(a, dtype=np.float32).reshape(-1)
    right = np.asarray(b, dtype=np.float32).reshape(-1)
    if left.size != right.size:
        raise ValueError("Embeddings have different sizes.")
    denominator = float(np.linalg.norm(left) * np.linalg.norm(right))
    if denominator < 1e-8:
        return 0.0
    return float(np.dot(left, right) / denominator)


@dataclass
class VoiceProfile:
    """Persisted mathematical fingerprint of the user's voice."""

    embedding: np.ndarray
    created_at: datetime
    sample_seconds: float
    model_name: str = SPEAKER_MODEL_NAME

    def save(self, path: Path | None = None) -> None:
        path = Path(path) if path else paths.VOICE_PROFILE_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "model": self.model_name,
            "dimension": int(self.embedding.size),
            "created_at": self.created_at.isoformat(timespec="seconds"),
            "sample_seconds": round(float(self.sample_seconds), 2),
            "embedding": [round(float(value), 6) for value in self.embedding],
        }
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path | None = None) -> "VoiceProfile | None":
        path = Path(path) if path else paths.VOICE_PROFILE_PATH
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            vector = np.asarray(payload["embedding"], dtype=np.float32)
            if vector.ndim != 1 or vector.size < 64:
                raise ValueError("Invalid embedding dimension")
            created = datetime.fromisoformat(str(payload["created_at"]))
            return cls(
                embedding=vector,
                created_at=created,
                sample_seconds=float(payload.get("sample_seconds", 0.0)),
                model_name=str(payload.get("model", SPEAKER_MODEL_NAME)),
            )
        except (OSError, KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
            log.warning("Could not load voice profile %s: %s", path, exc)
            return None

    @property
    def created_label(self) -> str:
        return self.created_at.strftime("%Y-%m-%d %H:%M")


def delete_profile(path: Path | None = None) -> None:
    target = Path(path) if path else paths.VOICE_PROFILE_PATH
    target.unlink(missing_ok=True)
