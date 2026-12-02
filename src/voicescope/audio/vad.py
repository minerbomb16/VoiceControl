"""Voice activity detection backends.

Two engines are available:

* ``silero`` — Silero VAD v5 running locally through ONNX Runtime.  The 2.3 MB
  model is downloaded once and cached in the user data directory.
* ``energy`` — a dependency-free RMS gate with an adaptive noise floor.  It is
  a useful fallback for offline machines and for comparing results during
  tests.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Protocol

import numpy as np

from .. import paths
from ..net import DownloadError, download_file
from .dsp import rms_dbfs

log = logging.getLogger(__name__)

SileroProgress = Callable[[int, int], None] | None

SILERO_SAMPLE_RATE = 16_000
SILERO_FRAME = 512

SILERO_URLS = (
    "https://raw.githubusercontent.com/snakers4/silero-vad/master/src/silero_vad/data/silero_vad.onnx",
    "https://raw.githubusercontent.com/snakers4/silero-vad/v5.1.2/src/silero_vad/data/silero_vad.onnx",
)


class VadUnavailable(RuntimeError):
    """Raised when a VAD backend cannot be initialised."""


class VadBackend(Protocol):
    name: str
    sample_rate: int
    frame_samples: int

    def reset(self) -> None: ...

    def process(self, frame: np.ndarray) -> float: ...


def ensure_silero_model(
    path: Path | None = None,
    progress: SileroProgress = None,
) -> Path:
    """Return the cached model path, downloading it when necessary."""
    path = Path(path or paths.SILERO_MODEL_PATH)
    if path.exists() and path.stat().st_size > 1_000_000:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for url in SILERO_URLS:
        try:
            download_file(url, path, progress=progress, timeout=90.0)
            log.info("Downloaded Silero VAD model to %s", path)
            return path
        except DownloadError as exc:
            errors.append(str(exc))
            log.warning("Could not download model from %s: %s", url, exc)
    raise VadUnavailable(
        "Could not download the Silero VAD model. Check your internet connection "
        "or use the energy detector.\n" + "\n".join(errors)
    )


class SileroVad:
    """Silero VAD v5 (or v4) through ONNX Runtime."""

    name = "silero"
    sample_rate = SILERO_SAMPLE_RATE
    frame_samples = SILERO_FRAME

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        auto_download: bool = True,
        progress: SileroProgress = None,
    ) -> None:
        try:
            import onnxruntime as ort
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise VadUnavailable(
                "Brak pakietu onnxruntime. Uruchom `uv sync`."
            ) from exc

        path = Path(model_path) if model_path else paths.SILERO_MODEL_PATH
        if not path.exists():
            if not auto_download:
                raise VadUnavailable(f"Silero VAD model missing: {path}")
            path = ensure_silero_model(path, progress=progress)

        options = ort.SessionOptions()
        options.log_severity_level = 3
        try:
            self._session = ort.InferenceSession(
                str(path),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:
            raise VadUnavailable(f"Could not load the Silero model: {exc}") from exc

        self.model_path = path
        self._inputs = {item.name: item for item in self._session.get_inputs()}
        self._outputs = {item.name: item for item in self._session.get_outputs()}
        self._state_name = "state" if "state" in self._inputs else next(
            (name for name in self._inputs if "state" in name), None
        )
        if self._state_name is None:
            raise VadUnavailable("The Silero model has no state input.")
        self._state_shape = self._resolve_state_shape(
            self._inputs[self._state_name].shape
        )
        self._has_sample_rate = "sr" in self._inputs
        self._sr = np.array(SILERO_SAMPLE_RATE, dtype=np.int64)
        self._output_name = next(
            (name for name in self._outputs if name in {"output", "prob"}),
            list(self._outputs)[0],
        )
        self._state_output = next(
            (name for name in self._outputs if name.lower().startswith("staten")),
            None,
        )
        self._state = np.zeros(self._state_shape, dtype=np.float32)
        # Silero v5 was trained with a 64-sample context prepended to every
        # 512-sample window.  v4 models (state width 64) do not use it.
        self._context_size = 64 if self._state_shape[-1] == 128 else 0
        self._context = np.zeros(self._context_size, dtype=np.float32)

    @staticmethod
    def _resolve_state_shape(shape: list) -> tuple[int, ...]:
        dims: list[int] = []
        for index, dim in enumerate(shape):
            if isinstance(dim, int) and dim > 0:
                dims.append(dim)
            elif index == 1:
                dims.append(1)
            else:
                dims.append(128 if index >= 2 else 2)
        return tuple(dims)

    def reset(self) -> None:
        self._state = np.zeros(self._state_shape, dtype=np.float32)
        self._context = np.zeros(self._context_size, dtype=np.float32)

    def process(self, frame: np.ndarray) -> float:
        data = np.asarray(frame, dtype=np.float32).reshape(-1)
        if data.size != SILERO_FRAME:
            raise ValueError(f"Silero expects {SILERO_FRAME} samples, got {data.size}")
        window = (
            np.concatenate((self._context, data))
            if self._context_size
            else data
        )
        feeds = {
            "input": window.reshape(1, -1),
            self._state_name: self._state,
        }
        if self._has_sample_rate:
            feeds["sr"] = self._sr
        outputs = self._session.run(None, feeds)
        values = dict(zip(self._outputs, outputs))
        probability = float(np.asarray(values[self._output_name]).reshape(-1)[0])
        if self._state_output:
            self._state = np.asarray(values[self._state_output], dtype=np.float32)
        if self._context_size:
            self._context = window[-self._context_size :].copy()
        return float(np.clip(probability, 0.0, 1.0))


class EnergyVad:
    """Adaptive RMS threshold detector (fallback, no model required)."""

    name = "energy"
    sample_rate = SILERO_SAMPLE_RATE
    frame_samples = SILERO_FRAME

    def __init__(self, threshold_db: float = -38.0) -> None:
        self.threshold_db = threshold_db
        self.noise_floor_db = -75.0

    def reset(self) -> None:
        self.noise_floor_db = -75.0

    def process(self, frame: np.ndarray) -> float:
        level = rms_dbfs(np.asarray(frame, dtype=np.float32))
        # Learn the background level only well below the gate so speech does
        # not drag the floor upwards.
        if level < self.threshold_db - 6.0:
            self.noise_floor_db = 0.995 * self.noise_floor_db + 0.005 * level
        margin = level - self.threshold_db
        probability = 1.0 / (1.0 + np.exp(-margin / 2.5))
        return float(np.clip(probability, 0.0, 1.0))


def create_vad(
    engine: str,
    *,
    energy_threshold_db: float = -38.0,
    silero_path: Path | None = None,
    auto_download: bool = True,
    progress: SileroProgress = None,
) -> VadBackend:
    if engine == "energy":
        return EnergyVad(energy_threshold_db)
    return SileroVad(silero_path, auto_download=auto_download, progress=progress)
