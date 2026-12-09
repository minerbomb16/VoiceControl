"""Configuration model, JSON persistence and validation."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from . import paths

log = logging.getLogger(__name__)

WHISPER_MODELS = (
    "tiny.en", "base.en", "small.en", "medium.en",
    "distil-large-v3", "large-v3-turbo",
    "tiny", "base", "small", "medium", "large-v3",
)
LANGUAGES = {
    "en": "English",
    "pl": "Polish",
    "de": "German",
    "auto": "Detect automatically",
}


@dataclass
class AudioConfig:
    """Input device and stream settings."""

    device_name: str = ""
    device_index: int = -1
    sample_rate: int = 16_000
    gain_db: float = 0.0
    use_default_device: bool = True

    @property
    def block_samples(self) -> int:
        # Silero VAD v5 expects 512-sample frames at 16 kHz (32 ms).
        return 512


@dataclass
class NoiseConfig:
    """Noise gate and noise-reduction settings applied before the VAD."""

    enabled: bool = True
    highpass_hz: int = 80
    gate_margin_db: float = 6.0
    absolute_floor_dbfs: float = -52.0
    denoise_strength: float = 0.65
    min_segment_snr_db: float = 8.0
    flatness_threshold: float = 0.72


@dataclass
class VadConfig:
    """Voice activity detection and segmentation parameters."""

    engine: str = "silero"  # "silero" | "energy"
    threshold: float = 0.50  # start-of-speech probability
    end_threshold: float = 0.35  # hysteresis for end-of-speech
    min_speech_ms: int = 180
    min_silence_ms: int = 700
    pre_roll_ms: int = 300
    tail_ms: int = 150
    min_segment_ms: int = 300
    max_segment_ms: int = 15_000
    energy_threshold_db: float = -38.0

    def as_segmenter_params(self) -> dict[str, Any]:
        return {
            "threshold": self.threshold,
            "end_threshold": self.end_threshold,
            "min_speech_ms": self.min_speech_ms,
            "min_silence_ms": self.min_silence_ms,
            "pre_roll_ms": self.pre_roll_ms,
            "tail_ms": self.tail_ms,
            "min_segment_ms": self.min_segment_ms,
            "max_segment_ms": self.max_segment_ms,
        }


@dataclass
class TranscriptionConfig:
    """Whisper settings (faster-whisper backend)."""

    enabled: bool = True
    model_size: str = "small.en"
    partial_model_size: str = "base.en"
    language: str = "en"
    device: str = "cpu"  # "cpu" | "cuda"
    compute_type: str = "int8"
    beam_size: int = 5
    live_preview: bool = True
    partial_interval_ms: int = 700
    hotwords: str = (
        "set volume, mute, unmute, open, close, calculator, notepad, "
        "Chrome, browser, screenshot"
    )

    @property
    def model_label(self) -> str:
        return f"faster-whisper · {self.model_size}"


@dataclass
class VoiceFilterConfig:
    """Speaker verification against the enrolled voice profile."""

    enabled: bool = False
    threshold: float = 0.50  # cosine similarity, higher = stricter
    enrollment_seconds: float = 6.0
    min_check_seconds: float = 0.9
    final_highlight_ms: int = 1100


@dataclass
class OverlayConfig:
    """Frameless, always-on-top feedback bar."""

    enabled: bool = True
    click_through: bool = True
    show_transcript: bool = True


@dataclass
class ControlConfig:
    """Voice commands and the agent that turns text into actions.

    Control is off until the user enables it. The API key is never stored
    here: it is read from the ``VOICESCOPE_API_KEY`` environment variable.
    """

    enabled: bool = True
    prefer_local: bool = True
    local_url: str = "http://localhost:11434/v1"
    local_model: str = ""
    hosted_url: str = "https://openrouter.ai/api/v1"
    hosted_model: str = ""
    max_steps: int = 15


@dataclass
class AppConfig:
    audio: AudioConfig = field(default_factory=AudioConfig)
    noise: NoiseConfig = field(default_factory=NoiseConfig)
    vad: VadConfig = field(default_factory=VadConfig)
    transcription: TranscriptionConfig = field(default_factory=TranscriptionConfig)
    voice: VoiceFilterConfig = field(default_factory=VoiceFilterConfig)
    overlay: OverlayConfig = field(default_factory=OverlayConfig)
    control: ControlConfig = field(default_factory=ControlConfig)
    max_history: int = 100
    theme: str = "dark"

    # ------------------------------------------------------------------ io
    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        path = path or paths.CONFIG_PATH
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            log.warning("Could not load configuration %s: %s", path, exc)
            return cls()
        return cls.from_dict(raw)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AppConfig":
        cfg = cls()
        sections = {
            "audio": (cfg.audio, AudioConfig),
            "noise": (cfg.noise, NoiseConfig),
            "vad": (cfg.vad, VadConfig),
            "transcription": (cfg.transcription, TranscriptionConfig),
            "voice": (cfg.voice, VoiceFilterConfig),
            "overlay": (cfg.overlay, OverlayConfig),
            "control": (cfg.control, ControlConfig),
        }
        for name, (obj, klass) in sections.items():
            data = raw.get(name)
            if isinstance(data, dict):
                known = {f.name for f in fields(klass)}
                for key, value in data.items():
                    if key in known:
                        setattr(obj, key, value)
        scalar_fields = {f.name for f in fields(cls) if f.name not in sections}
        for key in scalar_fields:
            if key in raw:
                setattr(cfg, key, raw[key])
        cfg.normalize()
        return cfg

    def save(self, path: Path | None = None) -> None:
        path = path or paths.CONFIG_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        self.normalize()
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(path)

    # ----------------------------------------------------------- validation
    def normalize(self) -> None:
        audio = self.audio
        audio.sample_rate = 16_000
        audio.gain_db = _clamp(float(audio.gain_db), -24.0, 24.0)

        noise = self.noise
        noise.enabled = bool(noise.enabled)
        noise.highpass_hz = int(_clamp(noise.highpass_hz, 0, 300))
        noise.gate_margin_db = _clamp(float(noise.gate_margin_db), 0.0, 20.0)
        noise.absolute_floor_dbfs = _clamp(
            float(noise.absolute_floor_dbfs), -80.0, -20.0
        )
        noise.denoise_strength = _clamp(float(noise.denoise_strength), 0.0, 1.0)
        noise.min_segment_snr_db = _clamp(
            float(noise.min_segment_snr_db), 0.0, 20.0
        )
        noise.flatness_threshold = _clamp(
            float(noise.flatness_threshold), 0.3, 1.0
        )

        vad = self.vad
        if vad.engine not in {"silero", "energy"}:
            vad.engine = "silero"
        vad.threshold = _clamp(float(vad.threshold), 0.05, 0.95)
        vad.end_threshold = _clamp(float(vad.end_threshold), 0.01, vad.threshold)
        vad.min_speech_ms = int(_clamp(vad.min_speech_ms, 64, 2_000))
        vad.min_silence_ms = int(_clamp(vad.min_silence_ms, 100, 4_000))
        vad.pre_roll_ms = int(_clamp(vad.pre_roll_ms, 0, 2_000))
        vad.tail_ms = int(_clamp(vad.tail_ms, 0, 1_000))
        vad.min_segment_ms = int(_clamp(vad.min_segment_ms, 100, 5_000))
        vad.max_segment_ms = int(
            _clamp(vad.max_segment_ms, vad.min_segment_ms + 500, 60_000)
        )
        vad.energy_threshold_db = _clamp(float(vad.energy_threshold_db), -80.0, -5.0)

        tr = self.transcription
        if tr.model_size not in WHISPER_MODELS:
            tr.model_size = "small.en"
        if tr.partial_model_size not in WHISPER_MODELS:
            tr.partial_model_size = "base.en"
        if tr.language not in LANGUAGES:
            tr.language = "en"
        if tr.model_size.endswith(".en"):
            tr.language = "en"
        if tr.partial_model_size.endswith(".en") and tr.language != "en":
            tr.partial_model_size = tr.partial_model_size[:-3]
        if tr.device not in {"cpu", "cuda"}:
            tr.device = "cpu"
        if tr.compute_type not in {"int8", "int8_float16", "float16", "float32"}:
            tr.compute_type = "int8" if tr.device == "cpu" else "float16"
        if tr.device == "cpu" and tr.compute_type in {"float16", "int8_float16"}:
            tr.compute_type = "int8"
        tr.beam_size = int(_clamp(tr.beam_size, 1, 5))
        tr.partial_interval_ms = int(_clamp(tr.partial_interval_ms, 300, 1_500))
        tr.hotwords = str(tr.hotwords or "").strip()[:500]

        voice = self.voice
        voice.threshold = _clamp(float(voice.threshold), 0.20, 0.90)
        voice.enrollment_seconds = _clamp(float(voice.enrollment_seconds), 3.0, 15.0)
        voice.min_check_seconds = _clamp(float(voice.min_check_seconds), 0.5, 3.0)
        voice.final_highlight_ms = int(_clamp(voice.final_highlight_ms, 500, 3_000))

        self.max_history = int(_clamp(self.max_history, 10, 1_000))

        control = self.control
        control.prefer_local = bool(control.prefer_local)
        control.local_url = control.local_url.strip() or "http://localhost:11434/v1"
        control.hosted_url = control.hosted_url.strip() or "https://openrouter.ai/api/v1"
        control.local_model = str(control.local_model).strip()
        control.hosted_model = str(control.hosted_model).strip()
        control.max_steps = int(_clamp(control.max_steps, 1, 60))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))
