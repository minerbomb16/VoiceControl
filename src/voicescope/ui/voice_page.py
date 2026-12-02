"""Voice profile page: enrollment, testing and speaker-filter sensitivity."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..audio.speaker import VoiceProfile
from ..config import AppConfig
from . import theme
from .widgets import (
    Banner,
    Card,
    SliderField,
    WaveformView,
    divider,
    make_button,
)

_PROMPT_ENROLL = (
    'Read aloud: "Today I am checking how my voice sounds. The weather is nice, '
    'and I am speaking calmly, clearly, and at a normal pace."'
)
_PROMPT_TEST = (
    'Say in your own words: "This is a short sample of my voice to check whether '
    'the filter recognizes me."'
)


class VoicePage(QWidget):
    enrollRequested = pyqtSignal(float)
    testRequested = pyqtSignal(float)
    cancelRequested = pyqtSignal()
    deleteRequested = pyqtSignal()
    thresholdChanged = pyqtSignal(float)
    filterToggled = pyqtSignal(bool)

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._config = config
        self._profile: VoiceProfile | None = None
        self._capture_kind: str | None = None
        self._threshold_timer = QTimer(self)
        self._threshold_timer.setSingleShot(True)
        self._threshold_timer.setInterval(550)
        self._threshold_timer.timeout.connect(self._emit_threshold)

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
        layout.addWidget(self._build_profile_card())
        layout.addLayout(self._build_lower_cards())
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll)
        self.apply_config(config)

    # ------------------------------------------------------------------- build
    def _build_profile_card(self) -> Card:
        card = Card(
            "Your voice profile",
            "A short sample is enough to filter out other speakers.",
        )
        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet(
            f"color: {theme.AMBER}; font-size: 12px;"
        )
        self.status_text = QLabel("No voice profile")
        self.status_text.setStyleSheet(
            f"color: {theme.AMBER}; font-size: 14px; font-weight: 600;"
        )
        self.status_row = status_row
        status_row.addWidget(self.status_dot)
        status_row.addWidget(self.status_text)
        status_row.addStretch(1)
        card.body().addLayout(status_row)

        self.detail_label = QLabel(
            "Record 6 seconds of speech. We store only the mathematical "
            "voice-signature vector — the recording is discarded after analysis."
        )
        self.detail_label.setObjectName("Muted")
        self.detail_label.setWordWrap(True)
        card.body().addWidget(self.detail_label)

        self.prompt_box = QFrame()
        self.prompt_box.setStyleSheet(
            f"background: {theme.BG_ALT}; border: 1px solid {theme.BORDER_SOFT};"
            "border-radius: 10px;"
        )
        prompt_layout = QVBoxLayout(self.prompt_box)
        prompt_layout.setContentsMargins(14, 12, 14, 12)
        prompt_layout.setSpacing(4)
        prompt_title = QLabel("Text to read")
        prompt_title.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; font-weight: 600;"
        )
        self.prompt_label = QLabel(_PROMPT_ENROLL)
        self.prompt_label.setWordWrap(True)
        self.prompt_label.setStyleSheet(
            f"color: {theme.TEXT_SOFT}; font-size: 13px;"
        )
        prompt_layout.addWidget(prompt_title)
        prompt_layout.addWidget(self.prompt_label)
        card.body().addWidget(self.prompt_box)

        self.wave = WaveformView(max_points=200, compact=True)
        self.wave.setMinimumHeight(64)
        self.wave.setMaximumHeight(74)
        card.body().addWidget(self.wave)

        self.progress_row = QWidget()
        progress_layout = QHBoxLayout(self.progress_row)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        progress_layout.setSpacing(12)
        self.progress_label = QLabel("Ready to record")
        self.progress_label.setObjectName("Muted")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(8)
        self.cancel_button = make_button("Cancel", "ghost")
        self.cancel_button.clicked.connect(self.cancelRequested)
        progress_layout.addWidget(self.progress_label, 1)
        progress_layout.addWidget(self.progress_bar, 2)
        progress_layout.addWidget(self.cancel_button)
        self.progress_row.setVisible(False)
        card.body().addWidget(self.progress_row)

        self.analysis_label = QLabel("")
        self.analysis_label.setObjectName("Muted")
        self.analysis_label.setWordWrap(True)
        card.body().addWidget(self.analysis_label)
        card.body().addWidget(divider())

        actions = QHBoxLayout()
        actions.setSpacing(9)
        self.enroll_button = make_button("●  Record voice profile (6 s)", "primary")
        self.enroll_button.clicked.connect(self._request_enroll)
        self.test_button = make_button("Check match (4 s)", "default")
        self.test_button.clicked.connect(self._request_test)
        self.delete_button = make_button("Delete profile", "danger")
        self.delete_button.clicked.connect(self.deleteRequested)
        self.delete_button.setVisible(False)
        actions.addWidget(self.enroll_button)
        actions.addWidget(self.test_button)
        actions.addStretch(1)
        actions.addWidget(self.delete_button)
        card.body().addLayout(actions)
        self.test_button.setEnabled(False)
        return card

    def _build_lower_cards(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(16)

        filter_card = Card(
            "Filter sensitivity",
            "How closely a voice must match your profile.",
        )
        self.filter_check = QCheckBox("Filter utterances by my voice")
        self.filter_check.toggled.connect(self.filterToggled)
        filter_card.body().addWidget(self.filter_check)
        self.threshold = SliderField(
            "Match threshold",
            0.30,
            0.90,
            self._config.voice.threshold,
            step=0.01,
            scale=100,
            decimals=2,
            hint="Higher = stricter. Recommended 0.45–0.65. Lower = more of your "
            "own speech, but a higher risk of letting other voices through.",
        )
        self.threshold.valueChanged.connect(self._on_threshold_slider)
        filter_card.body().addWidget(self.threshold)
        self.threshold_note = QLabel(
            "The filter works from the next second of listening and compares "
            "voice signature, not the words."
        )
        self.threshold_note.setObjectName("Faint")
        self.threshold_note.setWordWrap(True)
        filter_card.body().addWidget(self.threshold_note)
        row.addWidget(filter_card, 3)

        how = Card("How it works", "Three steps, no recordings stored.")
        steps = (
            ("1", "Record profile", "6 seconds of your speech, once."),
            (
                "2",
                "Save the vector",
                "The model computes 256 numbers describing your voice. Audio disappears.",
            ),
            (
                "3",
                "Filter live",
                "Each utterance is compared with the profile before any text appears.",
            ),
        )
        for number, heading, body in steps:
            step_row = QHBoxLayout()
            step_row.setSpacing(10)
            number_label = QLabel(number)
            number_label.setFixedSize(24, 24)
            number_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number_label.setStyleSheet(
                f"background: rgba(91,140,255,0.16); color: {theme.ACCENT_BRIGHT};"
                "border-radius: 12px; font-weight: 700; font-size: 11px;"
            )
            text_col = QVBoxLayout()
            text_col.setSpacing(1)
            heading_label = QLabel(heading)
            heading_label.setStyleSheet(
                f"color: {theme.TEXT_SOFT}; font-size: 12.5px; font-weight: 600;"
            )
            body_label = QLabel(body)
            body_label.setObjectName("Faint")
            body_label.setWordWrap(True)
            text_col.addWidget(heading_label)
            text_col.addWidget(body_label)
            step_row.addWidget(number_label, 0, Qt.AlignmentFlag.AlignTop)
            step_row.addLayout(text_col, 1)
            how.body().addLayout(step_row)
        row.addWidget(how, 2)
        return row

    # ------------------------------------------------------------------- data
    def apply_config(self, config: AppConfig) -> None:
        self._config = config
        self.enroll_button.setText(
            f"●  Record voice profile ({config.voice.enrollment_seconds:.0f} s)"
        )
        self.threshold.blockSignals(True)
        self.threshold.set_value(config.voice.threshold)
        self.threshold.blockSignals(False)
        self.filter_check.blockSignals(True)
        self.filter_check.setChecked(config.voice.enabled)
        self.filter_check.blockSignals(False)

    def set_profile(self, profile: VoiceProfile | None) -> None:
        self._profile = profile
        available = profile is not None
        self.delete_button.setVisible(available)
        self.test_button.setEnabled(available and self._capture_kind is None)
        self.enroll_button.setText(
            (
                "●  Record a new profile"
                if available
                else "●  Record voice profile"
            )
            + f" ({self._config.voice.enrollment_seconds:.0f} s)"
        )
        if available:
            self.status_dot.setStyleSheet(
                f"color: {theme.GREEN}; font-size: 12px;"
            )
            self.status_text.setText("Voice profile active")
            self.status_text.setStyleSheet(
                f"color: {theme.GREEN}; font-size: 14px; font-weight: 600;"
            )
            self.detail_label.setText(
                f"Profile created {profile.created_label} · "
                f"sample {profile.sample_seconds:.1f} s · "
                f"embedding {profile.embedding.size}D. The recording is not stored."
            )
            self.prompt_box.setVisible(False)
        else:
            self.status_dot.setStyleSheet(
                f"color: {theme.AMBER}; font-size: 12px;"
            )
            self.status_text.setText("No voice profile")
            self.status_text.setStyleSheet(
                f"color: {theme.AMBER}; font-size: 14px; font-weight: 600;"
            )
            self.detail_label.setText(
                "Record a sample to enable filtering. We store only the mathematical "
                "voice-signature vector — the recording is discarded."
            )
            self.prompt_box.setVisible(True)

    def set_filter_enabled(self, enabled: bool) -> None:
        self.filter_check.blockSignals(True)
        self.filter_check.setChecked(enabled)
        self.filter_check.blockSignals(False)

    def set_threshold(self, value: float) -> None:
        self.threshold.blockSignals(True)
        self.threshold.set_value(value)
        self.threshold.blockSignals(False)

    # --------------------------------------------------------------- capturing
    def start_capture(self, kind: str, seconds: float) -> None:
        self._capture_kind = kind
        self.prompt_label.setText(
            _PROMPT_ENROLL if kind == "enroll" else _PROMPT_TEST
        )
        self.prompt_box.setVisible(True)
        self.progress_row.setVisible(True)
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_label.setText(f"Recording… 0.0 / {seconds:.1f} s")
        self.analysis_label.setText(
            "Speak now. The sample is not saved — it will be discarded after analysis."
        )
        self.set_busy(True)
        self.cancel_button.setVisible(True)
        self.wave.clear()
        self.wave.set_active(True)

    def update_progress(self, done: float, total: float) -> None:
        if self._capture_kind is None:
            return
        ratio = 0.0 if total <= 0 else min(1.0, done / total)
        self.progress_bar.setValue(int(ratio * 1000))
        self.progress_label.setText(f"Recording… {done:.1f} / {total:.1f} s")

    def push_level(self, rms_db: float, probability: float) -> None:
        self.wave.push_level(rms_db, probability >= self._config.vad.threshold)

    def finish_capture(self, *, analysing: bool = True) -> None:
        self.cancel_button.setVisible(False)
        self.progress_bar.setValue(1000)
        self.progress_label.setText("Sample recorded")
        self.wave.set_active(False)
        if analysing:
            self.progress_bar.setRange(0, 0)
            self.analysis_label.setText(
                "Analyzing voice signature… This can take a moment the first time."
            )

    def set_analysis_status(self, text: str, tone: str = "muted") -> None:
        colors = {
            "muted": theme.MUTED,
            "busy": theme.AMBER,
            "success": theme.GREEN,
            "error": theme.RED,
        }
        self.analysis_label.setText(text)
        self.analysis_label.setStyleSheet(
            f"color: {colors.get(tone, theme.MUTED)}; font-size: 12px;"
        )

    def set_busy(self, busy: bool) -> None:
        self.enroll_button.setEnabled(not busy)
        self.test_button.setEnabled(not busy and self._profile is not None)
        self.filter_check.setEnabled(not busy)
        self.threshold.setEnabled(not busy)
        self.delete_button.setEnabled(not busy)

    def reset_capture(self) -> None:
        self._capture_kind = None
        self.progress_row.setVisible(False)
        self.progress_bar.setRange(0, 1000)
        self.cancel_button.setVisible(False)
        self.wave.set_active(False)
        self.set_busy(False)
        if self._profile is None:
            self.prompt_box.setVisible(True)
        else:
            self.prompt_box.setVisible(False)

    def show_test_result(self, score: float, threshold: float) -> None:
        passed = score >= threshold
        if passed:
            self.banner.show_message(
                f"Voice recognized: similarity {score:.2f} ≥ threshold {threshold:.2f}. "
                "The filter would accept this utterance.",
                "success",
                9000,
            )
            self.set_analysis_status(
                f"Similarity {score:.2f} — matches the profile (threshold {threshold:.2f}).",
                "success",
            )
        else:
            self.banner.show_message(
                f"Voice rejected: similarity {score:.2f} < threshold {threshold:.2f}. "
                "The filter would skip this utterance.",
                "warning",
                9000,
            )
            self.set_analysis_status(
                f"Similarity {score:.2f} — below the threshold {threshold:.2f}.",
                "error",
            )
        self.reset_capture()

    def show_banner(
        self, text: str, kind: str = "info", timeout_ms: int = 0
    ) -> None:
        self.banner.show_message(text, kind, timeout_ms)

    # --------------------------------------------------------------- actions
    def _request_enroll(self) -> None:
        self.enrollRequested.emit(self._config.voice.enrollment_seconds)

    def _request_test(self) -> None:
        if self._profile is not None:
            self.testRequested.emit(4.0)

    def _on_threshold_slider(self, value: float) -> None:
        self.threshold_note.setText(
            f"Current threshold: {value:.2f}. Changes are saved automatically."
        )
        self._threshold_timer.start()

    def _emit_threshold(self) -> None:
        self.thresholdChanged.emit(self.threshold.value())
