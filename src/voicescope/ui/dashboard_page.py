"""Live speech-to-text dashboard.

The live text is the centre of the application: it grows while the user is
speaking, flashes green when the utterance is complete, and then disappears
(as if handed to a downstream process).
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..config import AppConfig
from . import theme
from .widgets import (
    ArcGauge,
    Banner,
    Card,
    LevelMeter,
    Spinner,
    WaveformView,
    chip,
    divider,
    make_button,
)

_EVENT_COLORS = {
    "info": theme.ACCENT_BRIGHT,
    "speech": theme.CYAN,
    "final": theme.GREEN,
    "filter": theme.AMBER,
    "error": theme.RED,
    "success": theme.GREEN,
    "transcription": theme.PURPLE,
}

_STATE_CONTENT = {
    "idle": (
        "Ready to listen",
        "Start listening — text will appear live as you speak.",
    ),
    "starting": ("Starting…", "Opening the microphone and loading models."),
    "listening": (
        "Listening…",
        "Speak freely. Text will appear here before you finish your sentence.",
    ),
    "checking": (
        "Checking speaker…",
        "Comparing your voice signature with the profile.",
    ),
    "speech": (
        "I hear you…",
        "Live transcription appears below.",
    ),
    "recording": (
        "Recording voice sample…",
        "The sample is only used to compute your profile — audio is not saved.",
    ),
    "processing": (
        "Finishing transcription…",
        "The text will be ready to hand off to further processes.",
    ),
}


class DashboardPage(QWidget):
    startStopRequested = pyqtSignal()
    voiceProfileRequested = pyqtSignal()
    clearLogRequested = pyqtSignal()
    finalDisplayFinished = pyqtSignal()

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self._threshold = config.vad.threshold
        self._listening = False
        self._final_active = False
        self._session_phrases = 0
        self._session_speech = 0.0
        self._rejected = 0
        self._last_score: float | None = None
        self._final_timer = QTimer(self)
        self._final_timer.setSingleShot(True)
        self._final_timer.timeout.connect(self._clear_after_final)
        self._rejection_timer = QTimer(self)
        self._rejection_timer.setSingleShot(True)
        self._rejection_timer.timeout.connect(self._clear_rejection_message)
        self._activity_timer = QTimer(self)
        self._activity_timer.setSingleShot(True)
        self._activity_timer.timeout.connect(self._clear_control_activity)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 8)
        layout.setSpacing(16)

        self.banner = Banner()
        layout.addWidget(self.banner)
        layout.addWidget(self._build_hero())
        layout.addLayout(self._build_middle())
        layout.addWidget(self._build_events())
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.apply_config(config)

    # ------------------------------------------------------------------- build
    def _build_hero(self) -> QWidget:
        hero = QFrame()
        hero.setObjectName("Hero")
        layout = QVBoxLayout(hero)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(20)
        text_col = QVBoxLayout()
        text_col.setSpacing(5)
        self.state_title = QLabel("Ready to listen")
        self.state_title.setObjectName("HeroTitle")
        self.state_subtitle = QLabel("")
        self.state_subtitle.setObjectName("Muted")
        self.state_subtitle.setWordWrap(True)
        self.state_subtitle.setMaximumWidth(680)
        text_col.addWidget(self.state_title)
        text_col.addWidget(self.state_subtitle)
        text_col.addSpacing(6)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.start_button = make_button("▶  Start listening", "primary")
        self.start_button.setMinimumWidth(200)
        self.start_button.setFixedHeight(42)
        self.start_button.clicked.connect(self.startStopRequested)
        self.profile_button = make_button("My voice", "default")
        self.profile_button.setFixedHeight(42)
        self.profile_button.clicked.connect(self.voiceProfileRequested)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.profile_button)
        buttons.addStretch(1)
        text_col.addLayout(buttons)

        self.device_label = QLabel("Microphone: —")
        self.device_label.setObjectName("Faint")
        self.device_label.setWordWrap(True)
        text_col.addWidget(self.device_label)
        top.addLayout(text_col, 1)

        gauge_col = QVBoxLayout()
        gauge_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.gauge = ArcGauge()
        self.gauge.set_threshold(self._threshold)
        gauge_col.addWidget(self.gauge)
        gauge_hint = QLabel("Speech probability")
        gauge_hint.setObjectName("Faint")
        gauge_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        gauge_col.addWidget(gauge_hint)
        top.addLayout(gauge_col)
        layout.addLayout(top)

        layout.addWidget(divider())

        level_header = QHBoxLayout()
        level_header.setSpacing(8)
        level_title = QLabel("Signal level")
        level_title.setObjectName("Muted")
        self.level_value = QLabel("— dB")
        self.level_value.setObjectName("Value")
        self.gain_chip = chip("gain 0 dB")
        self.voice_chip = chip("no voice profile")
        self.control_chip = chip("voice control off")
        self.threshold_chip = chip("VAD threshold 0.50", accent=True)
        level_header.addWidget(level_title)
        level_header.addWidget(self.level_value)
        level_header.addStretch(1)
        level_header.addWidget(self.gain_chip)
        level_header.addWidget(self.voice_chip)
        level_header.addWidget(self.control_chip)
        level_header.addWidget(self.threshold_chip)
        layout.addLayout(level_header)

        self.meter = LevelMeter()
        layout.addWidget(self.meter)
        self.wave = WaveformView(max_points=230)
        self.wave.setMinimumHeight(78)
        self.wave.setMaximumHeight(96)
        layout.addWidget(self.wave)
        return hero

    def _build_middle(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(16)

        self.text_card = Card("Live text", "Transcription appears while you speak.")
        header = self.text_card.header_layout
        if header is not None:
            self.live_status = QLabel("Waiting for speech")
            self.live_status.setObjectName("Chip")
            self.live_status.setFixedHeight(24)
            self.live_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
            header.addWidget(self.live_status, 0, Qt.AlignmentFlag.AlignTop)

        self.transcript = QLabel("Start speaking — text will appear here live.")
        self.transcript.setObjectName("LiveText")
        self.transcript.setWordWrap(True)
        self.transcript.setMinimumHeight(112)
        self.transcript.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
        )
        self.transcript.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._set_placeholder(True)
        self.text_card.body().addWidget(self.transcript, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.word_count = QLabel("0 words")
        self.word_count.setObjectName("Faint")
        self.speaker_label = QLabel("")
        self.speaker_label.setObjectName("Faint")
        footer.addWidget(self.word_count)
        footer.addWidget(self.speaker_label)
        footer.addStretch(1)
        self.final_hint = QLabel("A completed phrase turns green and disappears.")
        self.final_hint.setObjectName("Faint")
        footer.addWidget(self.final_hint)
        self.text_card.body().addLayout(footer)
        row.addWidget(self.text_card, 3)

        session = Card("Session", "Current listening statistics.")
        stats = QHBoxLayout()
        stats.setSpacing(22)
        self.phrases_value = QLabel("0")
        self.phrases_value.setObjectName("BigNumber")
        self.speech_value = QLabel("0.0 s")
        self.speech_value.setObjectName("BigNumber")
        self.rejected_value = QLabel("0")
        self.rejected_value.setObjectName("BigNumber")
        for value, caption_text in (
            (self.phrases_value, "phrases"),
            (self.speech_value, "speech"),
            (self.rejected_value, "other voices"),
        ):
            column = QVBoxLayout()
            column.setSpacing(0)
            column.addWidget(value)
            caption = QLabel(caption_text)
            caption.setObjectName("Faint")
            column.addWidget(caption)
            stats.addLayout(column)
        stats.addStretch(1)
        session.body().addLayout(stats)
        session.body().addWidget(divider())

        self.profile_status = QLabel("Voice profile: inactive")
        self.profile_status.setStyleSheet(
            f"color: {theme.AMBER}; font-size: 12.5px; font-weight: 600;"
        )
        self.profile_status.setWordWrap(True)
        session.body().addWidget(self.profile_status)
        profile_hint = QLabel(
            "Filtering removes other speakers. The profile is only a "
            "voice-signature vector — no recording."
        )
        profile_hint.setObjectName("Muted")
        profile_hint.setWordWrap(True)
        session.body().addWidget(profile_hint)
        manage = make_button("Manage voice profile", "default")
        manage.clicked.connect(self.voiceProfileRequested)
        session.body().addWidget(manage)
        session.body().addWidget(divider())
        self.control_status = QLabel("Voice control: off")
        self.control_status.setObjectName("Muted")
        self.control_status.setWordWrap(True)
        session.body().addWidget(self.control_status)

        self.control_activity_row = QWidget()
        activity_layout = QHBoxLayout(self.control_activity_row)
        activity_layout.setContentsMargins(0, 0, 0, 0)
        activity_layout.setSpacing(8)
        self.control_spinner = Spinner(18)
        self.control_activity = QLabel("")
        self.control_activity.setWordWrap(True)
        activity_layout.addWidget(self.control_spinner)
        activity_layout.addWidget(self.control_activity, 1)
        self.control_activity_row.setVisible(False)
        session.body().addWidget(self.control_activity_row)

        self.last_score_label = QLabel("Last match: —")
        self.last_score_label.setObjectName("Faint")
        session.body().addWidget(self.last_score_label)
        info = QLabel(
            "When a phrase ends, the text is ready to hand off to further "
            "processes. Nothing is saved yet."
        )
        info.setObjectName("Faint")
        info.setWordWrap(True)
        session.body().addWidget(info)
        row.addWidget(session, 2)
        return row

    def _build_events(self) -> Card:
        card = Card("Event log", "Session flow and voice-filter decisions.")
        header = card.header_layout
        if header is not None:
            clear_button = make_button("Clear", "ghost")
            clear_button.clicked.connect(self.clearLogRequested)
            header.addWidget(clear_button)
        self.events = QTableWidget(0, 3)
        self.events.setHorizontalHeaderLabels(["Time", "Event", "Details"])
        self.events.verticalHeader().setVisible(False)
        self.events.setShowGrid(False)
        self.events.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.events.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.events.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.events.setAlternatingRowColors(False)
        self.events.setFixedHeight(160)
        header_view = self.events.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header_view.resizeSection(0, 82)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header_view.resizeSection(1, 175)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.events.verticalHeader().setDefaultSectionSize(29)
        card.body().addWidget(self.events)
        return card

    # ------------------------------------------------------------------- state
    def apply_config(self, config: AppConfig) -> None:
        self._config = config
        self._threshold = config.vad.threshold
        self.gauge.set_threshold(config.vad.threshold)
        self.gain_chip.setText(f"gain {config.audio.gain_db:+.0f} dB")
        self.threshold_chip.setText(f"VAD threshold {config.vad.threshold:.2f}")

    def set_device(self, text: str) -> None:
        self.device_label.setText(f"Microphone: {text}")

    def set_engine_state(self, state: str) -> None:
        if self._final_active:
            return
        title, subtitle = _STATE_CONTENT.get(state, _STATE_CONTENT["idle"])
        self.state_title.setText(title)
        self.state_subtitle.setText(subtitle)
        self.wave.set_active(state in {"listening", "checking", "speech", "recording"})
        if state == "idle":
            self.set_live_status("Waiting for speech", "muted")
    def set_listening(self, listening: bool) -> None:
        self._listening = listening
        self.start_button.setText(
            "■  Stop listening" if listening else "▶  Start listening"
        )
        if not listening:
            self.meter.reset()
            self.gauge.reset()
            self.level_value.setText("— dB")
            if not self._final_active:
                self.clear_text()
                self.wave.clear()

    def set_level(self, rms_db: float, peak_db: float, probability: float) -> None:
        self.meter.set_level(rms_db, peak_db)
        self.level_value.setText(f"{rms_db:5.1f} dB" if rms_db > -90 else "— dB")
        self.gauge.set_value(probability)
        self.wave.push_level(rms_db, probability >= self._threshold)

    def set_voice_profile(self, available: bool, enabled: bool, threshold: float) -> None:
        if available and enabled:
            self.voice_chip.setText(f"voice filter · threshold {threshold:.2f}")
            self.voice_chip.setObjectName("ChipAccent")
            self.profile_status.setText(
                "Voice profile: active — other voices are skipped"
            )
            self.profile_status.setStyleSheet(
                f"color: {theme.GREEN}; font-size: 12.5px; font-weight: 600;"
            )
        elif available:
            self.voice_chip.setText("profile ready · filter off")
            self.voice_chip.setObjectName("Chip")
            self.profile_status.setText("Voice profile: ready, filtering off")
            self.profile_status.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 12.5px; font-weight: 600;"
            )
        else:
            self.voice_chip.setText("no voice profile")
            self.voice_chip.setObjectName("Chip")
            self.profile_status.setText(
                "Voice profile: none — all voices are transcribed"
            )
            self.profile_status.setStyleSheet(
                f"color: {theme.AMBER}; font-size: 12.5px; font-weight: 600;"
            )
        self.voice_chip.style().unpolish(self.voice_chip)
        self.voice_chip.style().polish(self.voice_chip)

    def set_control_status(self, text: str, tone: str = "muted") -> None:
        colors = {
            "muted": theme.FAINT,
            "success": theme.GREEN,
            "warning": theme.AMBER,
            "error": theme.RED,
        }
        self.control_status.setText(text)
        self.control_status.setStyleSheet(
            f"color: {colors.get(tone, theme.MUTED)}; font-size: 11.5px;"
        )
        chip_text = "voice control: off"
        if "ready" in text.lower():
            chip_text = "voice control: ready"
        elif "commands only" in text.lower():
            chip_text = "voice control: commands"
        elif "error" in text.lower() or "could not" in text.lower():
            chip_text = "voice control: error"
        self.control_chip.setText(chip_text)
        self.control_chip.setObjectName(
            "ChipAccent" if tone == "success" else "Chip"
        )
        self.control_chip.style().unpolish(self.control_chip)
        self.control_chip.style().polish(self.control_chip)

    def set_control_activity(
        self,
        text: str,
        tone: str = "muted",
        *,
        busy: bool = False,
        auto_hide_ms: int = 8000,
    ) -> None:
        colors = {
            "muted": theme.MUTED,
            "success": theme.GREEN,
            "warning": theme.AMBER,
            "error": theme.RED,
        }
        self._activity_timer.stop()
        if not text:
            self._clear_control_activity()
            return
        self.control_activity_row.setVisible(True)
        self.control_spinner.set_running(busy)
        self.control_activity.setText(text)
        self.control_activity.setStyleSheet(
            f"color: {colors.get(tone, theme.MUTED)}; font-size: 12px; font-weight: 500;"
        )
        if not busy and auto_hide_ms:
            self._activity_timer.start(auto_hide_ms)

    def _clear_control_activity(self) -> None:
        self.control_spinner.set_running(False)
        self.control_activity.clear()
        self.control_activity_row.setVisible(False)

    def set_live_status(self, text: str, tone: str = "muted") -> None:
        colors = {
            "muted": (theme.MUTED, "rgba(132,145,168,0.12)", theme.BORDER),
            "live": (theme.ACCENT_BRIGHT, "rgba(91,140,255,0.14)", "rgba(91,140,255,0.40)"),
            "speech": (theme.CYAN, "rgba(34,211,238,0.14)", "rgba(34,211,238,0.40)"),
            "final": (theme.GREEN, "rgba(52,211,153,0.14)", "rgba(52,211,153,0.45)"),
            "filter": (theme.AMBER, "rgba(251,191,36,0.12)", "rgba(251,191,36,0.40)"),
            "error": (theme.RED, "rgba(248,113,113,0.12)", "rgba(248,113,113,0.40)"),
        }
        color, background, border = colors.get(tone, colors["muted"])
        self.live_status.setText(text)
        self.live_status.setStyleSheet(
            f"color: {color}; background: {background}; border: 1px solid {border};"
            "border-radius: 11px; padding: 4px 10px; font-size: 11.5px; font-weight: 600;"
        )

    # ------------------------------------------------------------------ text
    def show_partial(self, text: str) -> None:
        if self._final_active:
            return
        self._rejection_timer.stop()
        self._set_final_style(False)
        self._set_placeholder(False)
        self.transcript.setText(text or "…")
        self.word_count.setText(self._words_label(text))
        self.set_live_status("Live text", "live")

    def show_checking(self) -> None:
        if self._final_active:
            return
        self.set_live_status("Checking speaker…", "filter")
        if self._is_placeholder:
            self.transcript.setText("Checking whether this is your voice…")
            self.transcript.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 19px; font-weight: 500;"
            )
            self._set_placeholder(False)

    def show_rejected(self, score: float, duration: float = 0.0) -> None:
        self._rejected += 1
        self.rejected_value.setText(str(self._rejected))
        self.set_live_status("Different voice — skipped", "filter")
        detail = f"match {score:.2f}" if score >= 0 else "no analysis"
        self.log_event(
            "Skipped utterance",
            f"{detail} · {duration:.1f} s" if duration else detail,
            "filter",
        )
        if self._is_placeholder and not self._final_active:
            self.transcript.setText(
                "This was not your voice — the utterance was skipped."
            )
            self.transcript.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 16px; font-weight: 500;"
            )
            self._set_placeholder(False)
            self._rejection_timer.start(3200)

    def _clear_rejection_message(self) -> None:
        if self._final_active:
            return
        if self.transcript.text().startswith("This was not"):
            self._set_placeholder(True)
            self.transcript.setText(
                "Start speaking — text will appear here live."
            )
            self.word_count.setText("0 words")

    def show_final(self, text: str, hold_ms: int, score: float | None = None) -> None:
        self._final_timer.stop()
        self._rejection_timer.stop()
        self._final_active = True
        self._set_placeholder(False)
        self._set_final_style(True)
        self.state_title.setText("Ready")
        self.state_subtitle.setText(
            "Phrase complete — the text is ready and will disappear shortly."
        )
        self.transcript.setText(text or "No speech recognized")
        self.word_count.setText(self._words_label(text))
        self.set_live_status("Ready", "final")
        if score is not None:
            self.speaker_label.setText(f"voice {score:.2f}")
        else:
            self.speaker_label.setText("")
        self._final_timer.start(max(400, hold_ms))

    def _clear_after_final(self) -> None:
        self._final_active = False
        self._set_final_style(False)
        self.clear_text()
        self.set_live_status("Waiting for speech", "muted")
        self.finalDisplayFinished.emit()

    def clear_text(self) -> None:
        self._final_timer.stop()
        self._rejection_timer.stop()
        self._final_active = False
        self._set_final_style(False)
        self._set_placeholder(True)
        self.transcript.setText("Start speaking — text will appear here live.")
        self.word_count.setText("0 words")
        self.speaker_label.setText("")
        self.final_hint.setVisible(True)

    def set_placeholder_message(self, text: str) -> None:
        self._set_placeholder(False)
        self.transcript.setText(text)
        self.transcript.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 16px; font-weight: 500;"
        )

    def _set_placeholder(self, placeholder: bool) -> None:
        self._is_placeholder = placeholder
        if placeholder:
            self.transcript.setStyleSheet(
                f"color: {theme.FAINT}; font-size: 18px; font-weight: 500;"
            )
        else:
            self.transcript.setStyleSheet(f"color: {theme.TEXT};")

    def _set_final_style(self, active: bool) -> None:
        self.text_card.setProperty("final", "true" if active else "false")
        self.text_card.style().unpolish(self.text_card)
        self.text_card.style().polish(self.text_card)
        self.text_card.update()
        if active:
            self.transcript.setStyleSheet(
                f"color: {theme.GREEN}; font-size: 20px; font-weight: 600;"
            )
            self.final_hint.setText("Phrase complete — the text will disappear shortly.")
        else:
            self.final_hint.setText(
                "A completed phrase turns green and disappears."
            )

    @staticmethod
    def _words_label(text: str) -> str:
        count = len(text.split())
        return f"{count} word" if count == 1 else f"{count} words"

    # ------------------------------------------------------------------ stats
    def register_final(self, segment) -> None:
        self._session_phrases += 1
        self._session_speech += segment.duration_s
        self._last_score = segment.speaker_score
        self.phrases_value.setText(str(self._session_phrases))
        self.speech_value.setText(f"{self._session_speech:.1f} s")
        if segment.speaker_score is not None:
            self.last_score_label.setText(
                f"Last match: {segment.speaker_score:.2f}"
            )
            self.speaker_label.setText(f"voice {segment.speaker_score:.2f}")
        else:
            self.last_score_label.setText("Last match: filter off")
            self.speaker_label.setText("")

    def log_event(self, event: str, details: str = "", kind: str = "info") -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.events.insertRow(0)
        time_item = QTableWidgetItem(timestamp)
        time_item.setForeground(QColor(theme.MUTED))
        event_item = QTableWidgetItem(event)
        event_item.setForeground(QColor(_EVENT_COLORS.get(kind, theme.TEXT)))
        details_item = QTableWidgetItem(details)
        details_item.setForeground(QColor(theme.TEXT_SOFT))
        self.events.setItem(0, 0, time_item)
        self.events.setItem(0, 1, event_item)
        self.events.setItem(0, 2, details_item)
        while self.events.rowCount() > max(30, self._config.max_history):
            self.events.removeRow(self.events.rowCount() - 1)

    def show_banner(
        self, text: str, kind: str = "info", timeout_ms: int = 0
    ) -> None:
        self.banner.show_message(text, kind, timeout_ms)

    def clear_events(self) -> None:
        self.events.setRowCount(0)
