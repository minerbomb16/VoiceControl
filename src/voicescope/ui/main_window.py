"""Main window: live speech-to-text orchestration.

No recordings are stored. The only persisted audio-derived data is the voice
profile embedding used to filter other speakers.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import numpy as np
from PyQt6.QtCore import QTimer, QUrl, Qt
from PyQt6.QtGui import QCloseEvent, QDesktopServices, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import APP_NAME, __version__, paths
from ..audio.devices import default_input_label
from ..audio.engine import AudioEngine
from ..audio.speaker import VoiceProfile, delete_profile
from ..audio.transcription import LiveTranscriptionService
from ..config import AppConfig
from . import theme
from .about_page import AboutPage
from .dashboard_page import DashboardPage
from .overlay import OverlayWindow
from .settings_page import SettingsPage
from .voice_page import VoicePage
from .widgets import BrandMark, StatePill, make_button, muted_label
from .workers import EmbeddingWorker

log = logging.getLogger(__name__)

PAGE_META = (
    (
        "Live test",
        "Speak and text appears instantly. Completed phrases turn green.",
    ),
    (
        "My voice",
        "Voice signature profile for filtering other speakers.",
    ),
    ("Settings", "Microphone, speech detection, transcription and overlay."),
    ("About", "How VoiceScope works and where data lives."),
)


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.profile: VoiceProfile | None = VoiceProfile.load()
        self.engine: AudioEngine | None = None
        self._engine_mode: str | None = None
        self._restart_after_stop = False
        self._pending_voice_action: tuple[str, float] | None = None
        self._resume_listening = False
        self._closing = False
        self._engine_state = "idle"
        self._live_key: str | None = None
        self._last_partial: dict[str, str] = {}
        self._finalizing_keys: set[str] = set()
        self._finalized_keys: set[str] = set()
        self._pending_segments: dict[str, object] = {}
        self._final_hold = False
        self._final_timer = QTimer(self)
        self._final_timer.setSingleShot(True)
        self._final_timer.timeout.connect(self._final_timeout)
        self._control_worker = None
        self._final_timeout_key: str | None = None
        self._warmup_pending = False
        self._control_pending = False
        self._control_result: tuple[str, bool] | None = None
        self._control_result_shown = False
        self._enrollment_purpose: str | None = None
        self._enrollment_cancelled = False
        self._capture_seconds = 0.0
        self._embedding_worker: EmbeddingWorker | None = None

        self.setWindowTitle(f"{APP_NAME} — live speech to text")
        self.resize(1360, 940)
        self.setMinimumSize(1080, 720)
        self.setWindowIcon(app_icon())

        self.transcriber = LiveTranscriptionService(self)
        self.transcriber.partial.connect(self._on_partial_text)
        self.transcriber.final.connect(self._on_final_text)
        self.transcriber.failed.connect(self._on_transcript_failed)
        self.transcriber.status.connect(self._on_transcriber_status)
        self.transcriber.modelReady.connect(self._on_model_ready)
        self.transcriber.start()

        self.overlay = OverlayWindow(config.overlay)
        self.overlay.set_threshold(config.vad.threshold)
        self._build_ui()
        self._connect_pages()
        self._install_shortcuts()
        self._update_device_label()
        self._update_voice_ui()
        self.statusBar().showMessage("Ready", 3000)
        permanent = QLabel(f"Dane: {paths.DATA_DIR}")
        permanent.setObjectName("Faint")
        self.statusBar().addPermanentWidget(permanent)
        self.dashboard.log_event(
            "App started",
            f"Whisper {config.transcription.model_size} · "
            + ("voice profile active" if self.profile else "no voice profile"),
            "success",
        )
        self._start_control()

    # -------------------------------------------------------------------- ui
    def _build_ui(self) -> None:
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(central)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(238)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 22, 18, 18)
        side.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_row.addWidget(BrandMark(36))
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        brand = QLabel(APP_NAME)
        brand.setObjectName("Brand")
        brand_sub = QLabel("live speech to text")
        brand_sub.setObjectName("Faint")
        brand_text.addWidget(brand)
        brand_text.addWidget(brand_sub)
        brand_row.addLayout(brand_text, 1)
        side.addLayout(brand_row)
        side.addSpacing(22)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav_buttons: list[QPushButton] = []
        for index, label in enumerate(
            ("Live test", "My voice", "Settings", "About")
        ):
            button = make_button(label, "nav")
            button.setCheckable(True)
            button.setFixedHeight(40)
            button.clicked.connect(
                lambda checked=False, i=index: self._switch_page(i)
            )
            self.nav_group.addButton(button, index)
            self.nav_buttons.append(button)
            side.addWidget(button)
        side.addSpacing(14)

        hint_card = QFrame()
        hint_card.setStyleSheet(
            "background: rgba(52, 211, 153, 0.07); border: 1px solid "
            "rgba(52, 211, 153, 0.20); border-radius: 10px;"
        )
        hint_layout = QVBoxLayout(hint_card)
        hint_layout.setContentsMargins(12, 10, 12, 10)
        hint_layout.setSpacing(2)
        local_title = QLabel("●  Private")
        local_title.setStyleSheet(
            f"color: {theme.GREEN}; font-size: 11.5px; font-weight: 600;"
        )
        local_body = QLabel(
            "No recordings saved. The voice profile is just a feature vector."
        )
        local_body.setObjectName("Faint")
        local_body.setWordWrap(True)
        hint_layout.addWidget(local_title)
        hint_layout.addWidget(local_body)
        side.addWidget(hint_card)
        side.addStretch(1)

        side.addWidget(muted_label(f"v{__version__} · PyQt6", "Faint"))
        data_button = make_button("Folder danych", "link")
        data_button.clicked.connect(lambda: self._open_path(paths.DATA_DIR))
        side.addWidget(data_button)

        root.addWidget(sidebar)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(26, 20, 26, 14)
        content_layout.setSpacing(14)
        root.addWidget(content, 1)

        header = QHBoxLayout()
        header.setSpacing(16)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self.page_title = QLabel(PAGE_META[0][0])
        self.page_title.setObjectName("PageTitle")
        self.page_subtitle = QLabel(PAGE_META[0][1])
        self.page_subtitle.setObjectName("Muted")
        self.page_subtitle.setWordWrap(True)
        titles.addWidget(self.page_title)
        titles.addWidget(self.page_subtitle)
        header.addLayout(titles, 1)
        self.state_pill = StatePill()
        header.addWidget(self.state_pill, 0, Qt.AlignmentFlag.AlignTop)
        content_layout.addLayout(header)

        self.stack = QStackedWidget()
        self.dashboard = DashboardPage(self.config)
        self.voice_page = VoicePage(self.config)
        self.settings_page = SettingsPage(self.config)
        self.about_page = AboutPage()
        for page in (
            self.dashboard,
            self.voice_page,
            self.settings_page,
            self.about_page,
        ):
            self.stack.addWidget(page)
        content_layout.addWidget(self.stack, 1)
        self.nav_buttons[0].setChecked(True)

    def _connect_pages(self) -> None:
        dashboard = self.dashboard
        dashboard.startStopRequested.connect(self.toggle_listening)
        dashboard.voiceProfileRequested.connect(lambda: self._switch_page(1))
        dashboard.clearLogRequested.connect(dashboard.clear_events)
        dashboard.finalDisplayFinished.connect(self._on_final_display_finished)

        voice = self.voice_page
        voice.enrollRequested.connect(self._request_enrollment)
        voice.testRequested.connect(self._request_voice_test)
        voice.cancelRequested.connect(self._cancel_enrollment)
        voice.deleteRequested.connect(self._delete_profile)
        voice.thresholdChanged.connect(self._on_threshold_changed)
        voice.filterToggled.connect(self._on_filter_toggled)

        settings = self.settings_page
        settings.saved.connect(self._on_config_saved)
        settings.warmupRequested.connect(self._warmup_whisper)
        settings.voicePageRequested.connect(lambda: self._switch_page(1))
        settings.controlTestRequested.connect(self._test_control)
        settings.controlAgentTestRequested.connect(self._test_agent)
        settings.note.connect(lambda text: self._show_banner(text, "warning"))

        self.about_page.openPathRequested.connect(self._open_path)

    def _install_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.toggle_listening)
        QShortcut(QKeySequence("Ctrl+G"), self, activated=lambda: self._switch_page(1))
        QShortcut(QKeySequence("Ctrl+1"), self, activated=lambda: self._switch_page(0))
        QShortcut(QKeySequence("Ctrl+2"), self, activated=lambda: self._switch_page(1))
        QShortcut(QKeySequence("Ctrl+3"), self, activated=lambda: self._switch_page(2))
        QShortcut(QKeySequence("Ctrl+4"), self, activated=lambda: self._switch_page(3))
        QShortcut(QKeySequence("Escape"), self, activated=self.overlay.hide_now)
        QShortcut(QKeySequence("Ctrl+Shift+Escape"), self, activated=self.abort_control)

    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        title, subtitle = PAGE_META[index]
        self.page_title.setText(title)
        self.page_subtitle.setText(subtitle)
        self.nav_buttons[index].setChecked(True)

    # --------------------------------------------------------------- listening
    def toggle_listening(self) -> None:
        if self.engine is not None and self.engine.isRunning():
            if self._engine_mode == "listen":
                self.stop_listening()
            return
        self.start_listening()

    def start_listening(self) -> None:
        if self._closing:
            return
        if self._embedding_worker is not None and self._embedding_worker.isRunning():
            self._show_banner(
                "Wait for the voice profile analysis to finish.", "info", 5000
            )
            return
        if self.engine is not None and self.engine.isRunning():
            return
        if self.profile is None:
            self.profile = VoiceProfile.load()
        self._final_hold = False
        self._engine_state = "starting"
        self._live_key = None
        self._last_partial.clear()
        self._finalizing_keys.clear()
        self._finalized_keys.clear()
        self._pending_segments.clear()
        self.dashboard.clear_text()
        self.dashboard.set_listening(True)
        self.dashboard.set_engine_state("starting")
        self.dashboard.wave.clear()
        self._set_pill("checking", "Connecting…")
        self._update_device_label()

        filter_on = bool(self.profile and self.config.voice.enabled)
        engine = AudioEngine(
            self.config.audio,
            self.config.vad,
            noise=self.config.noise,
            mode="listen",
            voice_profile=self.profile.embedding if filter_on else None,
            voice_filter_enabled=filter_on,
            voice_threshold=self.config.voice.threshold,
            voice_min_seconds=self.config.voice.min_check_seconds,
            live_preview=bool(
                self.config.transcription.enabled
                and self.config.transcription.live_preview
            ),
            partial_interval_ms=self.config.transcription.partial_interval_ms,
            parent=self,
        )
        self._wire_engine(engine)
        self.engine = engine
        self._engine_mode = "listen"
        self._resume_listening = False
        if self.config.transcription.enabled:
            if not self.transcriber.isRunning():
                self.transcriber.start()
            self.transcriber.reset_queue()
            self.transcriber.preload(self.config.transcription)
            if self.config.voice.enabled and self.profile is None:
                self.dashboard.show_banner(
                    "Voice filtering is enabled but no profile exists. "
                    "Record a profile in My voice.",
                    "warning",
                    9000,
                )
            if not self.config.transcription.live_preview:
                self.dashboard.show_banner(
                    "Live preview is off — text will appear after the phrase ends.",
                    "info",
                    6000,
                )
        else:
            self.dashboard.show_banner(
                "Transcription is disabled. Enable it in Settings to see text.",
                "warning",
                9000,
            )
        self.dashboard.log_event("Listening", "Starting microphone…", "info")
        if self.config.overlay.enabled:
            self.overlay.show_listening()
        engine.start()

    def stop_listening(self) -> None:
        if self.engine is None or not self.engine.isRunning():
            return
        if self._engine_mode != "listen":
            return
        self.engine.request_stop()
        self.dashboard.set_engine_state("processing")
        self.dashboard.start_button.setEnabled(False)
        self._set_pill("checking", "Stopping…")

    def _wire_engine(self, engine: AudioEngine) -> None:
        engine.level.connect(self._on_level)
        engine.stateChanged.connect(self._on_engine_state)
        engine.speechStarted.connect(self._on_speech_started)
        engine.partialAudio.connect(self._on_partial_audio)
        engine.segmentReady.connect(self._on_segment)
        engine.enrollmentReady.connect(self._on_enrollment_ready)
        engine.recordProgress.connect(self._on_record_progress)
        engine.voiceDecision.connect(self._on_voice_decision)
        engine.voiceRejected.connect(self._on_voice_rejected)
        engine.status.connect(self._on_engine_status)
        engine.error.connect(self._on_engine_error)
        engine.finished.connect(self._on_engine_finished)

    def _on_engine_state(self, state: str) -> None:
        self._engine_state = state
        if self._engine_mode == "enroll":
            if state == "recording":
                self._set_pill("recording", "Recording sample")
            return
        if state == "listening" and (self._finalizing_keys or self._final_hold):
            self.dashboard.set_engine_state("processing")
            self._set_pill("checking", "Transcription")
            return
        pills = {
            "starting": ("checking", "Connecting…"),
            "listening": ("listening", "Listening"),
            "checking": ("checking", "Checking voice"),
            "speech": ("speech", "Speech"),
            "idle": ("idle", "Idle"),
        }
        self.dashboard.set_engine_state(state)
        if state in pills:
            self._set_pill(*pills[state])
        if state == "checking":
            self.dashboard.set_live_status("Checking speaker…", "filter")
            if self.config.overlay.enabled:
                self.overlay.show_checking()
        elif state == "speech":
            self.dashboard.set_live_status("Live text", "live")
            if self.config.overlay.enabled:
                self.overlay.show_speech()
        elif state == "idle":
            if self._finalizing_keys or self._final_hold:
                self.dashboard.set_engine_state("processing")
                self._set_pill("checking", "Transcription")
            elif not self._final_hold:
                self.overlay.fade_out()

    def _on_level(self, rms_db: float, peak_db: float, probability: float) -> None:
        if self._engine_mode == "enroll":
            self.voice_page.push_level(rms_db, probability)
            return
        self.dashboard.set_level(rms_db, peak_db, probability)
        if self.config.overlay.enabled:
            self.overlay.push_level(rms_db, probability)

    def _on_speech_started(self) -> None:
        self.dashboard.log_event("Speech detected", "New phrase…", "speech")

    def _on_partial_audio(self, key: str, seq: int, audio) -> None:
        if not self.config.transcription.enabled:
            return
        self._live_key = key
        self.transcriber.submit_partial(
            key,
            seq,
            np.asarray(audio, dtype=np.float32),
            16_000,
            self.config.transcription,
        )

    def _on_partial_text(self, key: str, seq: int, text: str) -> None:
        if key in self._finalized_keys or key in self._finalizing_keys:
            return
        if not text:
            return
        if self.engine is None and not self._finalizing_keys and not self._final_hold:
            return
        self._last_partial[key] = text
        if self._final_hold:
            return
        if key != self._live_key:
            return
        self.dashboard.show_partial(text)
        if (
            self.config.overlay.enabled
            and self.config.overlay.show_transcript
        ):
            self.overlay.show_partial(text)
        if self.engine is not None:
            self._set_pill("speech", "Speech")

    def _on_segment(self, segment) -> None:
        key = segment.key or segment.id
        segment.key = key
        self._pending_segments[key] = segment
        self._finalizing_keys.add(key)
        self.dashboard.register_final(segment)
        self.dashboard.log_event(
            "Phrase closed",
            f"{segment.duration_s:.1f} s · VAD: {segment.reason}",
            "speech",
        )
        if not self.config.transcription.enabled:
            self._present_final(
                key, self._last_partial.get(key, ""), segment.speaker_score
            )
            return
        self.dashboard.set_engine_state("processing")
        self.dashboard.set_live_status("Finishing transcription…", "filter")
        self._set_pill("checking", "Transcription")
        if self.config.overlay.enabled:
            self.overlay.show_finalizing()
        self._final_timeout_key = key
        self._final_timer.start(60_000)
        if not self.transcriber.isRunning():
            self.transcriber.start()
        self.transcriber.submit_final(
            key, segment.audio, segment.sample_rate, self.config.transcription
        )

    def _on_final_text(self, key: str, text: str) -> None:
        segment = self._pending_segments.pop(key, None)
        if segment is None and key not in self._finalizing_keys:
            return
        self._final_timer.stop()
        self._final_timeout_key = None
        self._finalizing_keys.discard(key)
        if not text:
            text = self._last_partial.get(key, "")
        score = getattr(segment, "speaker_score", None)
        if text:
            self._handoff_text(text, segment)
        self._present_final(key, text, score)

    def _handoff_text(self, text: str, segment) -> None:
        """Pass the transcript to voice control when it is enabled."""
        log.info(
            "Text ready for downstream processing (%d characters, %.1f s of speech)",
            len(text),
            getattr(segment, "duration_s", 0.0),
        )
        if self._control_worker is not None:
            self._control_pending = True
            self._control_result = None
            self._control_result_shown = False
            self.dashboard.set_control_activity(
                "Processing command…", "muted", busy=True
            )
            self.statusBar().showMessage("Processing voice command…", 5000)
            self._control_worker.submit(text)
        else:
            self.dashboard.set_control_activity(
                "Voice control is not running — command not executed.",
                "warning",
                busy=False,
            )

    def _start_control(self) -> None:
        """Create the control worker from the settings, if control is enabled."""
        settings = self.config.control
        self._stop_control()
        if not settings.enabled:
            self._set_control_ui("Voice control: off", "muted")
            self.dashboard.log_event(
                "Voice control", "Disabled in Settings", "info"
            )
            return
        try:
            from ..actions.windows import WindowsDesktop
            from ..commands import CommandRouter
            from ..control_setup import api_key_from_environment, build_model, system_prompt
            from ..control_tools import build_registry, default_commands
            from ..control_worker import ControlWorker
            from .. import paths

            desktop = WindowsDesktop()
            desktop.check_dependencies()
            router = CommandRouter()
            for spec in default_commands():
                router.add(spec)
            api_key = api_key_from_environment()
            model = build_model(
                local_url=settings.local_url,
                local_model=settings.local_model,
                hosted_url=settings.hosted_url,
                hosted_model=settings.hosted_model,
                api_key=api_key,
            )
            self._control_worker = ControlWorker(
                build_registry(desktop),
                router,
                model,
                log_path=paths.DATA_DIR / "actions.jsonl",
                max_steps=settings.max_steps,
                instructions=system_prompt(),
            )
            self._control_worker.finished.connect(self._on_control_result)
            self._control_worker.start()
            if model is None:
                status = "Voice control: commands only (no model configured)"
                self._set_control_ui(status, "warning")
                self.dashboard.log_event(
                    "Voice control",
                    "Enabled. Built-in commands work; configure a model for free-form requests.",
                    "warning",
                )
            else:
                local = settings.local_model or "-"
                hosted = settings.hosted_model or "-"
                status = f"Voice control: ready — local: {local}; hosted: {hosted}"
                tone = "success"
                if settings.hosted_model and not api_key and not settings.local_model:
                    status += " (VOICESCOPE_API_KEY is missing)"
                    tone = "warning"
                self._set_control_ui(status, tone)
                self.dashboard.log_event(
                    "Voice control", "Enabled. Commands and agent are active.", "final"
                )
        except Exception as exc:
            self._control_worker = None
            log.exception("Could not start voice control")
            self._set_control_ui(f"Voice control: error — {exc}", "error")
            self.dashboard.log_event(
                "Voice control", f"Could not start: {exc}", "error"
            )

    def _stop_control(self) -> None:
        if self._control_worker is not None:
            self._control_worker.shutdown()
            self._control_worker = None

    def _set_control_ui(self, text: str, tone: str = "muted") -> None:
        self.dashboard.set_control_status(text, tone)
        self.settings_page.set_control_status(text, tone)

    def _test_control(self) -> None:
        if self._control_worker is None:
            self._show_banner(
                "Voice control is not running. Enable it, save the settings and "
                "make sure the Windows action packages are installed.",
                "warning",
                9000,
            )
            return
        self._control_worker.submit("list windows")
        self.dashboard.log_event(
            "Voice control", "Test request: list windows", "info"
        )

    def _test_agent(self) -> None:
        if self._control_worker is None:
            self._show_banner(
                "Voice control is not running. Enable it and save the settings.",
                "warning",
                9000,
            )
            return
        if not (self.config.control.local_model or self.config.control.hosted_model):
            self._show_banner(
                "No model is configured. Set a local Ollama model or a hosted "
                "model in Settings first.",
                "warning",
                9000,
            )
            return
        self._control_worker.submit(
            "Use the list_windows tool and tell me how many windows are open."
        )
        self.dashboard.log_event(
            "Agent test", "Request sent to the configured model…", "info"
        )

    def _on_control_result(self, source: str, text: str) -> None:
        """Show what a command or the agent did."""
        if not text:
            return
        if source == "command":
            success = not text.startswith("error")
            label = "Command"
        elif source == "none":
            success = False
            label = "Control"
        else:
            success = not text.lower().startswith(("error", "i couldn't", "i can't", "sorry"))
            label = "Agent"
        kind = "final" if success else ("warning" if source == "none" else "error")
        self.dashboard.log_event(label, text, kind)
        self.statusBar().showMessage(text[:300], 8000)
        self._control_pending = False
        self._control_result = (text, success)
        self._control_result_shown = False
        self.dashboard.set_control_activity(
            text if len(text) <= 220 else text[:217].rstrip() + "...",
            "success" if success else ("warning" if source == "none" else "error"),
            busy=False,
            auto_hide_ms=9000,
        )
        if self._final_hold or self._finalizing_keys:
            # The green transcript marker is still visible; show the command
            # result after it clears.
            return
        self._show_control_after_final()

    def _show_control_after_final(self) -> None:
        """Display a pending command result, or the processing spinner."""
        if self._control_result is not None and not self._control_result_shown:
            text, success = self._control_result
            self._control_result_shown = True
            if self.config.overlay.enabled:
                self.overlay.show_control_result(text, success)
            self._set_pill("result" if success else "error", "Done" if success else "Failed")
            return
        if self._control_pending:
            if (
                self.config.overlay.enabled
                and self._engine_state not in {"speech"}
            ):
                self.overlay.show_command_processing()
            self._set_pill("processing", "Executing…")

    def abort_control(self) -> None:
        """Stop the agent before its next action."""
        if self._control_worker is not None:
            self._control_worker.abort()
            self.dashboard.log_event("Agent", "Stopped by user", "error")

    def _present_final(self, key: str, text: str, score: float | None) -> None:
        self._finalized_keys.add(key)
        self._finalizing_keys.discard(key)
        self._pending_segments.pop(key, None)
        self._last_partial.pop(key, None)
        self._final_hold = True
        hold = self.config.voice.final_highlight_ms
        self.dashboard.show_final(text, hold, score)
        if self.config.overlay.enabled:
            if self.config.overlay.show_transcript:
                self.overlay.show_final(text, hold)
            else:
                self.overlay.fade_out()
        self._set_pill("final", "Ready")
        self.dashboard.log_event(
            "Text ready",
            f"{len(text)} characters · ready to hand off to further processes",
            "final",
        )

    def _on_final_display_finished(self) -> None:
        self._final_hold = False
        self.dashboard.speaker_label.setText("")
        if self.engine is not None and self._engine_mode == "listen":
            self.dashboard.set_engine_state(self._engine_state)
            if self._engine_state == "speech" and self._live_key:
                text = self._last_partial.get(self._live_key)
                if text and self._live_key not in self._finalized_keys:
                    self.dashboard.show_partial(text)
                    if (
                        self.config.overlay.enabled
                        and self.config.overlay.show_transcript
                    ):
                        self.overlay.show_partial(text)
                    self._set_pill("speech", "Speech")
                    self._show_control_after_final()
                    return
            pills = {
                "listening": ("listening", "Listening"),
                "checking": ("checking", "Checking voice"),
                "speech": ("speech", "Speech"),
            }
            self._set_pill(*pills.get(self._engine_state, ("listening", "Listening")))
        else:
            self.dashboard.set_engine_state("idle")
            self._set_pill("idle", "Idle")
        self._show_control_after_final()

    def _final_timeout(self) -> None:
        key = self._final_timeout_key
        if key is None:
            return
        self._final_timeout_key = None
        self.dashboard.show_banner(
            "Transcription is taking too long. Try again or choose a smaller model.",
            "error",
            9000,
        )
        text = self._last_partial.get(key, "")
        segment = self._pending_segments.get(key)
        score = getattr(segment, "speaker_score", None)
        self._present_final(key, text, score)

    def _on_transcript_failed(self, key: str, message: str) -> None:
        if key == "__warmup__":
            self._warmup_pending = False
            self.settings_page.set_model_error(message)
            self._show_banner(message, "error", 12000)
            return
        self.dashboard.log_event("Transcription error", message.splitlines()[0], "error")
        if key in self._finalizing_keys:
            self._final_timer.stop()
            self._final_timeout_key = None
            self._finalizing_keys.discard(key)
            text = self._last_partial.get(key, "")
            segment = self._pending_segments.get(key)
            self._show_banner(message, "error", 15000)
            if self.config.overlay.enabled:
                self.overlay.show_error("Could not process speech")
            self._present_final(key, text, getattr(segment, "speaker_score", None))
        else:
            self.dashboard.set_live_status("Transcription error", "error")
            self.dashboard.set_placeholder_message(
                "Could not process speech. Check the model and your connection."
            )
            self._show_banner(message, "error", 15000)
            self.statusBar().showMessage("Transcription preview error.", 6000)

    def _on_transcriber_status(self, text: str) -> None:
        self.statusBar().showMessage(text, 8000)
        if self._warmup_pending:
            self.settings_page.set_model_busy(True, text)
        if self.engine is not None and self.config.overlay.enabled:
            if text.startswith("Loading Whisper model"):
                self.overlay.set_detail(text)

    def _on_model_ready(self, label: str) -> None:
        self.settings_page.set_model_ready(f"Model ready: {label}")
        if self._warmup_pending:
            self._warmup_pending = False
            self._show_banner(f"Whisper model ready: {label}", "success", 6000)
            self.dashboard.log_event("Whisper model", label, "success")
            self.statusBar().showMessage(f"Model ready: {label}", 6000)

    def _warmup_whisper(self, config) -> None:
        self._warmup_pending = True
        self.settings_page.set_model_busy(True, "Preparing model…")
        if not self.transcriber.isRunning():
            self.transcriber.start()
        self.transcriber.preload(config)
        self.dashboard.log_event(
            "Whisper model",
            f"Downloading / loading: {config.model_size}",
            "info",
        )

    # ------------------------------------------------------------- voice filter
    def _on_voice_decision(self, matched: bool, score: float) -> None:
        if self._final_hold:
            return
        if matched:
            self.dashboard.set_live_status(
                f"Voice match ({score:.2f}) — transcribing", "live"
            )
            self._set_pill("speech", "Speech")
            self.dashboard.log_event(
                "Voice filter", f"Voice match · similarity {score:.2f}", "info"
            )
        else:
            self.dashboard.set_live_status("Different voice — skipping", "filter")
            self.dashboard.set_engine_state("listening")
            self._set_pill("checking", "Other voice")
            if self.config.overlay.enabled:
                self.overlay.show_rejected(score)
            if score < 0:
                self.dashboard.show_banner(
                    "Could not compare the voice. Check the speaker model.",
                    "warning",
                    8000,
                )
            QTimer.singleShot(1800, self._reset_pill_after_rejection)

    def _reset_pill_after_rejection(self) -> None:
        if self.engine is not None and not self._final_hold:
            self._set_pill("listening", "Listening")

    def _on_voice_rejected(self, score: float, duration: float) -> None:
        self.dashboard.show_rejected(score, duration)
        if self._live_key:
            self._last_partial.pop(self._live_key, None)

    def _update_voice_ui(self) -> None:
        available = self.profile is not None
        self.dashboard.set_voice_profile(
            available, self.config.voice.enabled, self.config.voice.threshold
        )
        self.voice_page.set_profile(self.profile)
        self.voice_page.apply_config(self.config)
        self.voice_page.set_filter_enabled(self.config.voice.enabled)
        self.voice_page.set_threshold(self.config.voice.threshold)
        self.settings_page.sync_voice_config(self.config.voice)

    def _on_threshold_changed(self, value: float) -> None:
        self.config.voice.threshold = float(value)
        try:
            self.config.save()
        except OSError:
            pass
        self.dashboard.set_voice_profile(
            self.profile is not None,
            self.config.voice.enabled,
            self.config.voice.threshold,
        )
        self.overlay.set_threshold(self.config.voice.threshold)
        if self.engine is not None:
            self.engine.voice_threshold = self.config.voice.threshold
        self.settings_page.sync_voice_config(self.config.voice)
        self.dashboard.log_event(
            "Voice filter threshold", f"{self.config.voice.threshold:.2f}", "info"
        )

    def _on_filter_toggled(self, enabled: bool) -> None:
        if enabled and self.profile is None:
            self.voice_page.set_filter_enabled(False)
            self.voice_page.show_banner(
                "Record a voice profile first to enable filtering.",
                "warning",
                8000,
            )
            return
        self.config.voice.enabled = bool(enabled)
        try:
            self.config.save()
        except OSError:
            pass
        self._update_voice_ui()
        self.dashboard.log_event(
            "Voice filter",
            "enabled" if enabled else "disabled",
            "info",
        )
        if self.engine is not None and self._engine_mode == "listen":
            self._restart_after_stop = True
            self.stop_listening()

    # --------------------------------------------------------------- enrollment
    def _request_enrollment(self, seconds: float) -> None:
        if self.profile is not None:
            answer = QMessageBox.question(
                self,
                "Voice profile",
                "You already have a voice profile. Replace it with a new sample?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._start_voice_capture("enroll", seconds)

    def _request_voice_test(self, seconds: float) -> None:
        if self.profile is None:
            self.voice_page.show_banner(
                "Record a voice profile first.", "warning", 6000
            )
            return
        self._start_voice_capture("test", seconds)

    def _start_voice_capture(self, purpose: str, seconds: float) -> None:
        if self._embedding_worker is not None:
            return
        if self.engine is not None and self.engine.isRunning():
            if self._engine_mode == "listen":
                self._resume_listening = True
                self._pending_voice_action = (purpose, seconds)
                self.stop_listening()
            return
        self._enrollment_cancelled = False
        self._enrollment_purpose = purpose
        self._capture_seconds = seconds
        self._final_hold = False
        self.dashboard.clear_text()
        self.dashboard.set_listening(False)
        self.voice_page.start_capture(purpose, seconds)
        self.voice_page.set_busy(True)
        engine = AudioEngine(
            self.config.audio,
            self.config.vad,
            mode="enroll",
            enroll_seconds=seconds,
            parent=self,
        )
        self._wire_engine(engine)
        self.engine = engine
        self._engine_mode = "enroll"
        self._set_pill("recording", "Voice profile")
        self._update_device_label()
        self.dashboard.log_event(
            "Profile sample",
            f"{purpose} · {seconds:.1f} s · no audio saved",
            "info",
        )
        self.overlay.hide_now()
        engine.start()

    def _on_record_progress(self, done: float, total: float) -> None:
        if self._engine_mode == "enroll":
            self.voice_page.update_progress(done, total)

    def _cancel_enrollment(self) -> None:
        if self._engine_mode == "enroll" and self.engine is not None:
            self._enrollment_cancelled = True
            self.engine.request_stop()
            self.voice_page.set_analysis_status("Recording cancelled.", "error")

    def _on_enrollment_ready(self, audio, seconds: float) -> None:
        if self._enrollment_cancelled:
            self.voice_page.reset_capture()
            self._resume_if_needed()
            return
        self._capture_seconds = float(seconds)
        self.voice_page.finish_capture(analysing=True)
        self.voice_page.set_analysis_status(
            "Analyzing voice signature… This can take a moment the first time.",
            "busy",
        )
        reference = self.profile.embedding if self._enrollment_purpose == "test" else None
        worker = EmbeddingWorker(
            np.asarray(audio, dtype=np.float32),
            16_000,
            reference=reference,
            parent=self,
        )
        worker.status.connect(
            lambda text: self.voice_page.set_analysis_status(text, "busy")
        )
        worker.embeddingReady.connect(self._on_profile_embedding)
        worker.similarityReady.connect(self._on_profile_test_score)
        worker.failed.connect(self._on_embedding_failed)
        worker.finished.connect(self._on_embedding_finished)
        self._embedding_worker = worker
        worker.start()

    def _on_profile_embedding(self, embedding) -> None:
        had_profile = self.profile is not None
        profile = VoiceProfile(
            embedding=np.asarray(embedding, dtype=np.float32),
            created_at=datetime.now(),
            sample_seconds=self._capture_seconds,
        )
        try:
            profile.save()
        except OSError as exc:
            self._show_banner(f"Could not save the voice profile: {exc}", "error")
        self.profile = profile
        if not had_profile:
            self.config.voice.enabled = True
            try:
                self.config.save()
            except OSError:
                pass
        self._update_voice_ui()
        self.voice_page.reset_capture()
        self.voice_page.set_analysis_status(
            "Profile ready. You can now filter other speakers.", "success"
        )
        self.voice_page.show_banner(
            "Voice profile saved. The recording has been discarded.", "success", 8000
        )
        self.dashboard.log_event(
            "Voice profile",
            f"saved {profile.embedding.size}D embedding · {self._capture_seconds:.1f} s sample",
            "success",
        )
        self._resume_if_needed()

    def _on_profile_test_score(self, score: float) -> None:
        self.voice_page.show_test_result(score, self.config.voice.threshold)
        self.dashboard.log_event(
            "Voice test", f"similarity {score:.2f}", "info"
        )
        self._resume_if_needed()

    def _on_embedding_failed(self, message: str) -> None:
        self.voice_page.set_analysis_status(message, "error")
        self.voice_page.show_banner(message, "error", 12000)
        self.voice_page.reset_capture()
        self.dashboard.log_event("Voice profile error", message.splitlines()[0], "error")
        self._resume_if_needed()

    def _on_embedding_finished(self) -> None:
        if self._embedding_worker is not None:
            self._embedding_worker.deleteLater()
            self._embedding_worker = None

    def _resume_if_needed(self) -> None:
        if not self._resume_listening or self._closing:
            return
        if self._embedding_worker is not None and self._embedding_worker.isRunning():
            QTimer.singleShot(200, self._resume_if_needed)
            return
        if self.engine is not None and self.engine.isRunning():
            QTimer.singleShot(250, self._resume_if_needed)
            return
        self._resume_listening = False
        QTimer.singleShot(150, self.start_listening)

    def _delete_profile(self) -> None:
        answer = QMessageBox.question(
            self,
            "Delete voice profile?",
            "Filtering will stop until you record a new profile.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_profile()
        except OSError as exc:
            self._show_banner(f"Could not delete the profile: {exc}", "error")
            return
        self.profile = None
        self.config.voice.enabled = False
        try:
            self.config.save()
        except OSError:
            pass
        self._update_voice_ui()
        self.voice_page.show_banner(
            "Voice profile deleted. There was no recording on disk anyway.",
            "info",
            6000,
        )
        self.dashboard.log_event("Voice profile", "deleted", "info")
        if self.engine is not None and self._engine_mode == "listen":
            self._restart_after_stop = True
            self.stop_listening()

    # ------------------------------------------------------------------ engine
    def _on_engine_status(self, text: str) -> None:
        self.statusBar().showMessage(text, 7000)
        if text.startswith("Device opened:") and self._engine_mode != "enroll":
            self.dashboard.set_device(text.split(":", 1)[1].strip())

    def _on_engine_error(self, message: str) -> None:
        log.error("Audio engine: %s", message)
        fallback = (
            "Switching to the energy detector" in message
            or "Voice filtering is disabled" in message
        )
        kind = "warning" if fallback else "error"
        self.dashboard.show_banner(message, kind, 15000)
        self.dashboard.log_event(
            "Fallback detector" if fallback else "Audio error",
            message.splitlines()[0],
            kind,
        )
        if not fallback:
            self._set_pill("error", "Error")
        if self._engine_mode == "enroll":
            self.voice_page.set_analysis_status(message, "error")
            self.voice_page.reset_capture()
            self._resume_if_needed()
        self.statusBar().showMessage(
            "Fallback mode — check details on the Live test page."
            if fallback
            else "Microphone error — check details on the Live test page.",
            12000,
        )
        if self.config.overlay.enabled and not fallback:
            self.overlay.show_error("Microphone error")

    def _on_engine_finished(self) -> None:
        engine = self.sender()
        if engine is not self.engine:
            return
        mode = self._engine_mode
        self.engine = None
        self._engine_mode = None
        if engine is not None:
            engine.deleteLater()
        self.dashboard.start_button.setEnabled(True)
        if mode == "enroll":
            if self._enrollment_cancelled:
                self.voice_page.reset_capture()
                self._resume_if_needed()
            elif self._embedding_worker is None:
                self.voice_page.reset_capture()
                self._resume_if_needed()
            return
        self.dashboard.set_listening(False)
        if self._finalizing_keys or self._final_hold:
            self.dashboard.set_engine_state("processing")
            self._set_pill("checking", "Transcription")
        else:
            self.dashboard.set_engine_state("idle")
            self._set_pill("idle", "Idle")
            self.overlay.fade_out()
        self.dashboard.log_event("Listening stopped", "", "info")

        if self._pending_voice_action is not None:
            purpose, seconds = self._pending_voice_action
            self._pending_voice_action = None
            QTimer.singleShot(120, lambda: self._start_voice_capture(purpose, seconds))
        elif self._restart_after_stop:
            self._restart_after_stop = False
            QTimer.singleShot(120, self.start_listening)

    # ------------------------------------------------------------------ config
    def _on_config_saved(self, new_config: AppConfig) -> None:
        self.config = new_config
        try:
            self.config.save()
        except OSError as exc:
            self._show_banner(f"Could not save configuration: {exc}", "error")
        self.dashboard.apply_config(self.config)
        self.overlay.update_config(self.config.overlay)
        self.overlay.set_threshold(self.config.vad.threshold)
        self.voice_page.apply_config(self.config)
        self._update_voice_ui()
        self._update_device_label()
        self.statusBar().showMessage("Settings saved.", 5000)
        self.dashboard.log_event("Settings", "Configuration saved", "success")
        self._start_control()
        if self.engine is not None and self.engine.isRunning():
            if self._engine_mode == "listen":
                self._show_banner(
                    "Settings saved — restarting listening to apply them.",
                    "success",
                    6000,
                )
                self._restart_after_stop = True
                self.stop_listening()
            else:
                self._show_banner(
                    "Settings saved. Changes will take effect on the next capture.",
                    "info",
                    7000,
                )

    def _update_device_label(self) -> None:
        audio = self.config.audio
        if audio.use_default_device:
            name = default_input_label().replace("System default — ", "Default: ")
        else:
            name = audio.device_name or f"device #{audio.device_index}"
        self.dashboard.set_device(
            f"{name}  ·  mono 16 kHz  ·  gain {audio.gain_db:+.0f} dB"
        )

    # ------------------------------------------------------------------ helpers
    def _set_pill(self, state: str, text: str) -> None:
        self.state_pill.set_state(state, text)

    def _show_banner(self, text: str, kind: str = "info", timeout_ms: int = 0) -> None:
        self.dashboard.show_banner(text, kind, timeout_ms)

    def _open_path(self, path: str) -> None:
        target = Path(path)
        try:
            if target.suffix:
                if not target.exists():
                    target = target.parent
            elif not target.exists():
                target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Could not open", str(exc))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    # -------------------------------------------------------------------- close
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._closing = True
        try:
            self.config.save()
        except OSError:
            pass
        if self.engine is not None and self.engine.isRunning():
            self.engine.request_stop()
            if not self.engine.wait(3000):
                log.warning("Audio thread did not stop — interrupting.")
                self.engine.terminate()
                self.engine.wait(1500)
        if self._embedding_worker is not None and self._embedding_worker.isRunning():
            if not self._embedding_worker.wait(4000):
                self._embedding_worker.terminate()
                self._embedding_worker.wait(1500)
        if self._control_worker is not None:
            self._control_worker.shutdown()
        self.transcriber.shutdown()
        self.overlay.hide_now()
        self.overlay.close()
        super().closeEvent(event)


def app_icon():
    """Draw the application icon (avoids shipping a binary asset)."""
    from PyQt6.QtCore import QPointF, QRectF
    from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap

    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(QPointF(0, 0), QPointF(64, 64))
    gradient.setColorAt(0.0, QColor(theme.ACCENT))
    gradient.setColorAt(1.0, QColor(theme.PURPLE))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(4, 4, 56, 56), 16, 16)
    painter.setBrush(QColor("#FFFFFF"))
    heights = (14, 28, 40, 24, 12)
    for index, height in enumerate(heights):
        x = 15 + index * 7.5
        painter.drawRoundedRect(QRectF(x, 32 - height / 2, 4, height), 2, 2)
    painter.end()
    return QIcon(pixmap)
