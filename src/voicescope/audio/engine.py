"""Microphone capture: live VAD, optional speaker filter, live transcripts.

No audio is ever written to disk. The engine emits short audio snapshots so a
worker can produce partial text while the user is still speaking, then one
final segment when the VAD closes the utterance.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
from dataclasses import dataclass
from typing import Any

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal

from ..config import AudioConfig, NoiseConfig, VadConfig
from .dsp import LinearResampler, db_to_gain, peak_dbfs, rms_dbfs, to_mono
from .noise_filter import NoiseFilter
from .segmenter import SegmenterParams, SpeechSegmenter
from .speaker import (
    SpeakerEmbedder,
    SpeakerError,
    cosine_similarity,
)
from .vad import SileroVad, VadBackend, VadUnavailable, create_vad

log = logging.getLogger(__name__)

TARGET_RATE = 16_000


@dataclass
class _LiveState:
    key: str
    checked: bool = False
    matched: bool = True
    score: float | None = None
    next_partial_s: float = 0.7
    next_check_s: float = 0.0
    best_score: float | None = None
    seq: int = 0
    rejection_emitted: bool = False


class AudioEngine(QThread):
    """Capture audio, detect speech and optionally verify the speaker.

    Modes:

    * ``listen`` — VAD segmentation, speaker filtering, live transcript chunks.
    * ``enroll`` — fixed-length voice sample for the profile (not saved).
    """

    level = pyqtSignal(float, float, float)  # rms dBFS, peak dBFS, VAD prob
    stateChanged = pyqtSignal(str)  # idle | starting | listening | checking | speech | recording
    speechStarted = pyqtSignal()
    partialAudio = pyqtSignal(str, int, object)  # segment key, seq, audio
    segmentReady = pyqtSignal(object)  # SpeechSegment (final utterance)
    enrollmentReady = pyqtSignal(object, float)  # audio, actual seconds
    recordProgress = pyqtSignal(float, float)
    voiceDecision = pyqtSignal(bool, float)  # matched, similarity
    voiceRejected = pyqtSignal(float, float)  # similarity, duration seconds
    status = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(
        self,
        audio: AudioConfig,
        vad: VadConfig,
        *,
        noise: NoiseConfig | None = None,
        mode: str = "listen",
        enroll_seconds: float = 6.0,
        voice_profile: np.ndarray | None = None,
        voice_filter_enabled: bool = False,
        voice_threshold: float = 0.60,
        voice_min_seconds: float = 0.9,
        live_preview: bool = True,
        partial_interval_ms: int = 700,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.audio_config = audio
        self.vad_config = vad
        self.mode = mode
        self._noise = (
            NoiseFilter(noise)
            if mode == "listen" and noise is not None and noise.enabled
            else None
        )
        self.enroll_seconds = float(enroll_seconds)
        self.voice_profile = (
            np.asarray(voice_profile, dtype=np.float32)
            if voice_profile is not None
            else None
        )
        self.voice_threshold = float(voice_threshold)
        self.voice_min_seconds = float(voice_min_seconds)
        self.live_preview = bool(live_preview)
        self.partial_interval_s = max(0.3, partial_interval_ms / 1000.0)
        self._want_voice_filter = bool(
            voice_filter_enabled and self.voice_profile is not None
        )
        self._voice_filter_active = False
        self._speaker: SpeakerEmbedder | None = None
        self._stop = threading.Event()
        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=160)
        self._segment_counter = 0
        self._live: _LiveState | None = None

    # ------------------------------------------------------------------ api
    def request_stop(self) -> None:
        self._stop.set()

    def stop_and_wait(self, timeout_ms: int = 4000) -> None:
        self.request_stop()
        if not self.wait(timeout_ms):
            log.warning("Audio thread did not stop within %s ms", timeout_ms)

    @property
    def voice_filter_active(self) -> bool:
        return self._voice_filter_active

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        device_index, device_rate = self._resolve_device()
        try:
            self._run_stream(device_index, device_rate)
        except Exception as exc:  # keep the GUI alive on backend failures
            log.exception("Audio engine error")
            self.error.emit(self._friendly_error(exc))
        finally:
            self.stateChanged.emit("idle")

    def _resolve_device(self) -> tuple[int | None, int]:
        import sounddevice as sd

        cfg = self.audio_config
        device: int | None = None
        info: dict[str, Any] | None = None
        try:
            devices = sd.query_devices()
        except Exception as exc:
            raise RuntimeError(f"Could not read the audio device list: {exc}") from exc
        if not cfg.use_default_device:
            try:
                if cfg.device_name:
                    for index, candidate in enumerate(devices):
                        if (
                            candidate.get("max_input_channels", 0) > 0
                            and candidate.get("name") == cfg.device_name
                        ):
                            device = index
                            info = candidate
                            break
                if info is None and 0 <= cfg.device_index < len(devices):
                    candidate = devices[cfg.device_index]
                    if candidate.get("max_input_channels", 0) > 0:
                        device = cfg.device_index
                        info = candidate
            except Exception:
                device = None
        if info is None:
            try:
                default = sd.default.device[0]
                if default is not None and default >= 0:
                    device = int(default)
                    info = devices[device]
            except Exception:
                info = None
        if info is None or info.get("max_input_channels", 0) <= 0:
            for index, candidate in enumerate(devices):
                if candidate.get("max_input_channels", 0) > 0:
                    device = index
                    info = candidate
                    break
        if info is None or info.get("max_input_channels", 0) <= 0:
            raise RuntimeError(
                "No microphone found. Connect an input device and refresh the list."
            )
        rate = int(info.get("default_samplerate") or 48_000)
        return device, rate

    def _run_stream(self, device: int | None, device_rate: int) -> None:
        import sounddevice as sd

        cfg = self.audio_config
        attempts: list[tuple[int, int]] = []
        for rate in (TARGET_RATE, device_rate):
            for channels in (1, 2):
                if (rate, channels) not in attempts:
                    attempts.append((rate, channels))

        last_error: Exception | None = None
        stream = None
        sample_rate = TARGET_RATE
        channels = 1
        for rate, ch in attempts:
            try:
                sd.check_input_settings(
                    device=device,
                    channels=ch,
                    samplerate=rate,
                    dtype="float32",
                )
                blocksize = max(512, int(rate * 0.032))
                stream = sd.InputStream(
                    device=device,
                    channels=ch,
                    samplerate=rate,
                    dtype="float32",
                    blocksize=blocksize,
                    callback=self._callback,
                )
                stream.start()
                sample_rate = rate
                channels = ch
                break
            except Exception as exc:
                last_error = exc
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass
                    stream = None
        if stream is None:
            raise RuntimeError(
                "Could not open the microphone (16 kHz and default sample rate). "
                f"Last error: {last_error}"
            )

        self.status.emit(
            f"Device opened: {sd.query_devices(device)['name']} · "
            f"{sample_rate} Hz · {channels} channel(s)"
        )

        resampler = (
            LinearResampler(sample_rate, TARGET_RATE)
            if sample_rate != TARGET_RATE
            else None
        )
        gain = db_to_gain(cfg.gain_db)
        vad_model: VadBackend | None = None
        segmenter: SpeechSegmenter | None = None
        if self.mode == "listen":
            vad_model, segmenter = self._build_vad()
            self._prepare_speaker()
            if self._noise is not None:
                self.status.emit(self._noise.describe())
            self.stateChanged.emit("listening")
        else:
            self.stateChanged.emit("recording")

        pending = np.zeros(0, dtype=np.float32)
        recorded: list[np.ndarray] = []
        target_samples = int(self.enroll_seconds * TARGET_RATE)
        recorded_samples = 0
        last_progress = 0.0

        try:
            while not self._stop.is_set():
                try:
                    block = self._queue.get(timeout=0.1)
                except queue.Empty:
                    continue
                data = to_mono(block) * gain
                if resampler is not None:
                    data = resampler.process(data)
                if data.size:
                    data = np.clip(data, -1.0, 1.0)
                    pending = np.concatenate((pending, data))

                while pending.size >= 512 and not self._stop.is_set():
                    frame = pending[:512]
                    pending = pending[512:]

                    if self.mode == "enroll":
                        recorded.append(frame.copy())
                        recorded_samples += frame.size
                        self.level.emit(rms_dbfs(frame), peak_dbfs(frame), 0.0)
                        elapsed = recorded_samples / TARGET_RATE
                        if elapsed - last_progress >= 0.05:
                            last_progress = elapsed
                            self.recordProgress.emit(
                                min(elapsed, self.enroll_seconds), self.enroll_seconds
                            )
                        if recorded_samples >= target_samples:
                            self._stop.set()
                            break
                        continue

                    assert vad_model is not None and segmenter is not None
                    filtered = frame
                    noise_info = None
                    if self._noise is not None:
                        noise_info = self._noise.process(
                            frame, speech_active=segmenter.in_speech
                        )
                        filtered = noise_info.audio
                    probability = vad_model.process(filtered)
                    # This is the extra layer before the VAD: a frame that is
                    # clearly below the adaptive noise gate cannot open a new
                    # phrase, even if the neural VAD is unsure.
                    if (
                        noise_info is not None
                        and noise_info.noise_like
                        and not segmenter.in_speech
                    ):
                        probability = min(probability, 0.02)
                    update = segmenter.process(filtered, probability)
                    self.level.emit(
                        rms_dbfs(filtered), peak_dbfs(filtered), probability
                    )
                    if update.started:
                        self._start_live_segment()
                    if update.discarded_ms:
                        self.status.emit(
                            f"Skipped a too-short fragment ({update.discarded_ms} ms)"
                        )
                    if self._live is not None:
                        self._process_live_audio(segmenter, final=False)
                    if update.finished is not None:
                        self._finish_live_segment(update.finished)
                        self.stateChanged.emit("listening")
        finally:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

        if self.mode == "enroll":
            audio = (
                np.concatenate(recorded)
                if recorded
                else np.zeros(0, dtype=np.float32)
            )
            if len(audio) > target_samples:
                audio = audio[:target_samples]
            if len(audio) == 0:
                self.error.emit("Could not capture a voice sample.")
            else:
                seconds = len(audio) / TARGET_RATE
                self.recordProgress.emit(seconds, self.enroll_seconds)
                self.enrollmentReady.emit(audio, seconds)
            return

        if segmenter is not None:
            leftover = segmenter.flush()
            if leftover is not None:
                self._finish_live_segment(leftover)

    # ------------------------------------------------------------- filtering
    def _prepare_speaker(self) -> None:
        if not self._want_voice_filter:
            self._voice_filter_active = False
            return
        self.status.emit("Loading speaker recognition model…")

        def progress(done: int, total: int) -> None:
            if total:
                self.status.emit(
                    f"Downloading speaker model: {done * 100 // total}%"
                )

        try:
            self._speaker = SpeakerEmbedder(progress=progress)
            self._voice_filter_active = True
            self.status.emit(
                f"Voice filter active (threshold {self.voice_threshold:.2f})."
            )
        except SpeakerError as exc:
            log.error("Speaker model unavailable: %s", exc)
            self.error.emit(
                f"{exc}\n\nVoice filtering is disabled for this session."
            )
            self._speaker = None
            self._voice_filter_active = False

    def _start_live_segment(self) -> None:
        self._segment_counter += 1
        self._live = _LiveState(
            key=f"seg-{self._segment_counter}",
            checked=not self._voice_filter_active,
            matched=not self._voice_filter_active,
            next_partial_s=0.7,
        )
        self.speechStarted.emit()
        self.stateChanged.emit(
            "checking" if self._voice_filter_active else "speech"
        )

    def _check_speaker(
        self, audio: np.ndarray, *, final: bool
    ) -> tuple[bool | None, float | None]:
        if not self._voice_filter_active or self._live is None:
            return True, None
        if self._live.checked:
            return self._live.matched, self._live.score
        if self._speaker is None:
            return True, None
        duration = audio.size / TARGET_RATE
        if duration < self.voice_min_seconds and not final:
            return None, None
        # Focus on the most recent seconds; speaker traits are stable there.
        window = audio[-int(4.0 * TARGET_RATE) :]
        try:
            embedding = self._speaker.embed(window, TARGET_RATE)
            score = cosine_similarity(self.voice_profile, embedding)
        except (SpeakerError, ValueError) as exc:
            self.error.emit(str(exc))
            self._live.checked = True
            self._live.matched = False
            self._live.score = None
            self.voiceDecision.emit(False, -1.0)
            return False, None
        best = max(score, self._live.best_score or score)
        self._live.best_score = best
        if score >= self.voice_threshold:
            self._live.checked = True
            self._live.matched = True
            self._live.score = score
            self.voiceDecision.emit(True, score)
            self.stateChanged.emit("speech")
            # Send the first partial immediately after the check.
            self._live.next_partial_s = 0.0
            return True, score
        if final or duration >= 2.2:
            self._live.checked = True
            self._live.matched = False
            self._live.score = best
            self.voiceDecision.emit(False, best)
            self.stateChanged.emit("listening")
            return False, best
        # Borderline short sample: try again with more audio before rejecting.
        self._live.next_check_s = duration + 0.6
        return None, score

    def _process_live_audio(
        self, segmenter: SpeechSegmenter, *, final: bool
    ) -> None:
        state = self._live
        if state is None:
            return
        duration = segmenter.active_duration_s()
        if self._voice_filter_active and not state.checked:
            if duration >= self.voice_min_seconds and duration >= state.next_check_s:
                audio = segmenter.active_audio()
                matched, _score = self._check_speaker(audio, final=False)
                if matched is None or not matched:
                    return
            else:
                return
        if not state.matched:
            return
        if not self.live_preview or final:
            return
        if duration >= state.next_partial_s:
            audio = segmenter.active_audio()
            if self._noise is not None:
                audio = self._noise.denoise(audio)
            state.seq += 1
            self.partialAudio.emit(state.key, state.seq, audio)
            state.next_partial_s = duration + self.partial_interval_s

    def _finish_live_segment(self, segment) -> None:
        if self._noise is not None and segment is not None:
            quality = self._noise.segment_quality(segment.audio)
            if not quality.ok:
                self.status.emit(
                    "Ignored a low-quality fragment "
                    f"(SNR {quality.snr_db:.1f} dB, speech {quality.speech_ratio:.0%})."
                )
                self._live = None
                self.stateChanged.emit("listening")
                return
            segment.audio = self._noise.denoise(segment.audio)
        state = self._live
        if state is None:
            self.segmentReady.emit(segment)
            return
        matched, score = True, state.score
        if self._voice_filter_active and not state.checked:
            matched, score = self._check_speaker(segment.audio, final=True)
            matched = bool(matched)
        elif self._voice_filter_active:
            matched = state.matched
            score = state.score
        segment.key = state.key
        segment.speaker_score = score
        segment.speaker_matched = matched
        if not matched:
            if not state.rejection_emitted:
                state.rejection_emitted = True
                self.voiceRejected.emit(
                    float(score) if score is not None else -1.0,
                    segment.duration_s,
                )
        else:
            self.segmentReady.emit(segment)
        self._live = None

    # ------------------------------------------------------------------ vad
    def _build_vad(self) -> tuple[VadBackend, SpeechSegmenter]:
        cfg = self.vad_config
        model: VadBackend | None = None
        if cfg.engine == "silero":
            self.status.emit("Loading Silero VAD model…")

            def progress(done: int, total: int) -> None:
                if total:
                    self.status.emit(
                        f"Downloading Silero VAD model: {done * 100 // total}%"
                    )

            try:
                model = SileroVad(progress=progress)
            except VadUnavailable as exc:
                log.error("Silero VAD unavailable: %s", exc)
                self.error.emit(
                    f"{exc}\n\nSwitching to the energy detector "
                    "(Settings → Detection → VAD engine)."
                )
        if model is None:
            model = create_vad(
                "energy", energy_threshold_db=cfg.energy_threshold_db
            )
            self.status.emit("Energy detector active (fallback).")
        else:
            self.status.emit("Silero VAD ready. Listening…")

        params = SegmenterParams(
            sample_rate=TARGET_RATE,
            frame_samples=512,
            **cfg.as_segmenter_params(),
        )
        return model, SpeechSegmenter(params)

    # -------------------------------------------------------------- callback
    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        if status:
            self.status.emit(f"Audio warning: {status}")
        try:
            self._queue.put_nowait(indata.copy())
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(indata.copy())
            except queue.Empty:
                pass

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        msg = str(exc)
        if "Invalid number of channels" in msg:
            hint = "The selected device has no audio input."
        elif "Unanticipated host error" in msg or "Error opening" in msg:
            if sys.platform == "win32":
                hint = (
                    "The microphone is in use by another app or access was denied. "
                    "Check the Windows microphone privacy settings."
                )
            elif sys.platform.startswith("linux"):
                hint = (
                    "The microphone may be in use or unavailable. Check your "
                    "system audio input settings and make sure PortAudio and an "
                    "ALSA, PulseAudio, or PipeWire input device are available."
                )
            else:
                hint = (
                    "The microphone is in use by another app or access was denied. "
                    "Check the system microphone permissions."
                )
        elif "device" in msg.lower() and "not found" in msg.lower():
            hint = "The selected device disappeared — refresh the device list."
        elif isinstance(exc, (RuntimeError, TypeError, ValueError, AttributeError)):
            hint = "An internal audio processing error occurred."
        else:
            hint = "Check the selected input device and try again."
        return f"{hint}\n\nDetails: {msg}"
