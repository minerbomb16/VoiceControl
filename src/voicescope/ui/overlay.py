"""Frameless always-on-top feedback overlay.

States: listening → checking speaker → live text → green final flash → hidden.
The overlay never shows text from a speaker rejected by the voice filter.
"""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer
from PyQt6.QtGui import QColor, QCursor, QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QStackedLayout,
    QVBoxLayout,
    QWidget,
)

from ..config import OverlayConfig
from . import theme
from .widgets import Spinner, WaveformView

_STATE_COLORS = {
    "listening": theme.ACCENT_BRIGHT,
    "checking": theme.AMBER,
    "speech": theme.CYAN,
    "finalizing": theme.AMBER,
    "result": theme.GREEN,
    "rejected": theme.AMBER,
    "recording": theme.RED,
    "error": theme.RED,
}


class OverlayWindow(QWidget):
    """Small Siri-like bar at the bottom of the screen.

    It never steals focus and (by default) is click-through, so it does not
    interrupt the user's workflow.
    """

    def __init__(self, config: OverlayConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._state = "hidden"
        self.threshold = 0.5
        self._fade_in = None
        self._fade_out = None
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)
        self._type_timer = QTimer(self)
        self._type_timer.setInterval(12)
        self._type_timer.timeout.connect(self._type_tick)
        self._type_full = ""
        self._type_pos = 0
        self._user_moved = False
        self._drag_offset: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(640, 196)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 12, 20, 24)
        self._card = QFrame()
        self._card.setObjectName("OverlayCard")
        self._set_card_style(final=False)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 150))
        self._card.setGraphicsEffect(shadow)
        outer.addWidget(self._card)

        layout = QVBoxLayout(self._card)
        layout.setContentsMargins(20, 14, 20, 16)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(8)
        self._dot = QLabel("●")
        self._dot.setStyleSheet(
            f"color: {theme.ACCENT_BRIGHT}; font-size: 10px; background: transparent;"
        )
        self._title = QLabel("Listening")
        self._title.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 12.5px; font-weight: 600; background: transparent;"
        )
        self._hint = QLabel("")
        self._hint.setStyleSheet(
            f"color: {theme.MUTED}; font-size: 11px; background: transparent;"
        )
        self._hint.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        header.addWidget(self._dot)
        header.addWidget(self._title)
        header.addStretch(1)
        header.addWidget(self._hint)
        layout.addLayout(header)

        # Waveform / indeterminate progress / final line share one slot.
        self._visual = QWidget()
        visual_layout = QStackedLayout(self._visual)
        visual_layout.setContentsMargins(0, 0, 0, 0)
        self._wave = WaveformView(max_points=150, compact=True)
        self._wave.setMinimumHeight(46)
        self._wave.setMaximumHeight(46)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)
        self._progress.setFixedHeight(5)
        self._progress.setStyleSheet(
            f"""
            QProgressBar {{ background: rgba(255,255,255,10); border: none; border-radius: 2px; }}
            QProgressBar::chunk {{ background: {theme.AMBER}; border-radius: 2px; }}
            """
        )
        progress_holder = QWidget()
        progress_layout = QVBoxLayout(progress_holder)
        progress_layout.setContentsMargins(10, 0, 10, 0)
        progress_layout.addStretch(1)
        progress_layout.addWidget(self._progress)
        progress_layout.addStretch(1)

        line_holder = QWidget()
        line_layout = QVBoxLayout(line_holder)
        line_layout.setContentsMargins(12, 0, 12, 0)
        line_layout.addStretch(1)
        self._result_line = QFrame()
        self._result_line.setFixedHeight(1)
        self._result_line.setStyleSheet(
            "background: rgba(52, 211, 153, 0.55); border: none;"
        )
        line_layout.addWidget(self._result_line)
        line_layout.addStretch(1)

        spinner_holder = QWidget()
        spinner_layout = QHBoxLayout(spinner_holder)
        spinner_layout.setContentsMargins(10, 0, 10, 0)
        spinner_layout.addStretch(1)
        self._spinner = Spinner(26)
        spinner_layout.addWidget(self._spinner)
        spinner_layout.addStretch(1)

        visual_layout.addWidget(self._wave)
        visual_layout.addWidget(progress_holder)
        visual_layout.addWidget(line_holder)
        visual_layout.addWidget(spinner_holder)
        self._visual_stack = visual_layout
        self._visual.setFixedHeight(46)
        layout.addWidget(self._visual)

        self._transcript = QLabel("")
        self._transcript.setWordWrap(True)
        self._transcript.setFixedHeight(38)
        self._transcript.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._transcript.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13.5px; background: transparent;"
        )
        layout.addWidget(self._transcript)

        self._apply_click_through(self.config.click_through)
        self.setWindowOpacity(0.0)

    # ------------------------------------------------------------------ config
    def update_config(self, config: OverlayConfig) -> None:
        self.config = config
        self._apply_click_through(config.click_through)
        if not config.enabled:
            self.hide_now()

    def set_threshold(self, threshold: float) -> None:
        self.threshold = max(0.0, min(1.0, float(threshold)))

    # ------------------------------------------------------------------- state
    def show_listening(self) -> None:
        if not self.config.enabled:
            return
        self._set_state("listening", "Listening", "Speak to your microphone")
        self._visual_stack.setCurrentIndex(0)
        self._spinner.set_running(False)
        self._wave.set_active(True)
        self._set_text("")
        self._set_card_style(final=False)
        self._present()

    def show_checking(self) -> None:
        if not self.config.enabled:
            return
        self._set_state("checking", "Checking speaker…", "Comparing voice signature")
        self._visual_stack.setCurrentIndex(0)
        self._spinner.set_running(False)
        self._wave.set_active(True)
        self._set_text("")
        self._set_card_style(final=False)
        self._present()

    def show_speech(self) -> None:
        if not self.config.enabled:
            return
        self._set_state("speech", "I hear you…", "Live transcription")
        self._visual_stack.setCurrentIndex(0)
        self._spinner.set_running(False)
        self._wave.set_active(True)
        self._set_card_style(final=False)
        self._present()

    def show_partial(self, text: str) -> None:
        if not self.config.enabled or not text:
            return
        self._set_state("speech", "I hear you…", "Live transcription")
        self._visual_stack.setCurrentIndex(0)
        self._spinner.set_running(False)
        self._wave.set_active(True)
        self._set_text(text)
        self._set_card_style(final=False)
        self._present()

    def show_finalizing(self) -> None:
        if not self.config.enabled:
            return
        self._set_state("finalizing", "Finishing transcription…", "Analyzing the full utterance")
        self._visual_stack.setCurrentIndex(1)
        self._spinner.set_running(False)
        self._wave.set_active(False)
        self._set_card_style(final=False)
        self._present()

    def show_final(self, text: str, hold_ms: int) -> None:
        if not self.config.enabled:
            return
        self._set_state("result", "Ready", "Text ready")
        self._visual_stack.setCurrentIndex(2)
        self._spinner.set_running(False)
        self._result_line.setStyleSheet(
            "background: rgba(52, 211, 153, 0.65); border: none;"
        )
        self._wave.set_active(False)
        self._set_text(text or "No speech recognized")
        self._transcript.setStyleSheet(
            f"color: {theme.GREEN}; font-size: 14px; background: transparent;"
        )
        self._set_card_style(final=True)
        self._present()
        self._hide_timer.start(max(500, hold_ms))

    def show_command_processing(self, detail: str = "Waiting for the result") -> None:
        """Spinner shown after the final transcript while the command runs."""
        if not self.config.enabled:
            return
        self._set_state("checking", "Executing command…", detail)
        self._visual_stack.setCurrentIndex(3)
        self._spinner.set_running(True)
        self._wave.set_active(False)
        self._hide_timer.stop()
        self._set_text("")
        self._set_card_style(final=False)
        self._present()

    def show_control_result(self, text: str, success: bool) -> None:
        """Show the result of a command/agent action."""
        if not self.config.enabled:
            return
        self._set_state(
            "result" if success else "error",
            "Command completed" if success else "Command failed",
            "",
        )
        self._visual_stack.setCurrentIndex(2)
        self._spinner.set_running(False)
        self._result_line.setStyleSheet(
            "background: rgba(52, 211, 153, 0.65); border: none;"
            if success
            else "background: rgba(248, 113, 113, 0.65); border: none;"
        )
        self._set_text(text or ("Done." if success else "The command failed."))
        self._transcript.setStyleSheet(
            f"color: {theme.GREEN if success else theme.RED}; font-size: 13px; background: transparent;"
        )
        self._set_card_style(final=success)
        self._present()
        self._hide_timer.start(6000 if success else 9000)

    def show_rejected(self, score: float) -> None:
        if not self.config.enabled:
            return
        self._set_state("rejected", "Different voice — skipping", "")
        self._visual_stack.setCurrentIndex(2)
        self._spinner.set_running(False)
        self._result_line.setStyleSheet(
            "background: rgba(251, 191, 36, 0.55); border: none;"
        )
        self._wave.set_active(False)
        self._set_text("This utterance does not belong to you.")
        self._transcript.setStyleSheet(
            f"color: {theme.AMBER}; font-size: 13px; background: transparent;"
        )
        self._set_card_style(final=False)
        self._present()
        self._hide_timer.start(2200)

    def show_error(self, text: str) -> None:
        if not self.config.enabled:
            return
        self._set_state("error", "Error", "")
        self._visual_stack.setCurrentIndex(2)
        self._spinner.set_running(False)
        self._result_line.setStyleSheet(
            "background: rgba(248, 113, 113, 0.55); border: none;"
        )
        self._wave.set_active(False)
        self._set_text(text)
        self._transcript.setStyleSheet(
            f"color: {theme.RED}; font-size: 13px; background: transparent;"
        )
        self._set_card_style(final=False)
        self._present()
        self._hide_timer.start(6000)

    def set_detail(self, text: str) -> None:
        self._hint.setText(text)

    def push_level(self, rms_db: float, probability: float) -> None:
        if not self.isVisible() or self._state not in {
            "listening",
            "checking",
            "speech",
        }:
            return
        self._wave.push_level(rms_db, probability >= self.threshold)
        self._hint.setText(f"VAD {probability * 100:.0f}%")

    def reset(self) -> None:
        self.hide_now()
        self._wave.clear()

    def hide_now(self) -> None:
        self._stop_animations()
        self._hide_timer.stop()
        self._type_timer.stop()
        self._spinner.set_running(False)
        self._set_state("hidden", "Idle", "")
        self.setWindowOpacity(0.0)
        self.hide()

    # --------------------------------------------------------------- internals
    def _set_state(self, state: str, title: str, hint: str) -> None:
        self._state = state
        color = _STATE_COLORS.get(state, theme.MUTED)
        self._dot.setStyleSheet(
            f"color: {color}; font-size: 10px; background: transparent;"
        )
        self._title.setText(title)
        self._hint.setText(hint)

    def _set_text(self, text: str, *, typed: bool = False) -> None:
        self._type_timer.stop()
        if len(text) > 150:
            text = text[:147].rstrip() + "…"
        if typed and text:
            self._type_full = text
            self._type_pos = 0
            self._transcript.setText("")
            self._type_timer.start()
            return
        self._transcript.setText(text)
        self._transcript.setStyleSheet(
            f"color: {theme.TEXT}; font-size: 13.5px; background: transparent;"
        )

    def _type_tick(self) -> None:
        self._type_pos += 2
        self._transcript.setText(self._type_full[: self._type_pos])
        if self._type_pos >= len(self._type_full):
            self._type_timer.stop()

    def _set_card_style(self, *, final: bool) -> None:
        if final:
            background = "rgba(13, 36, 28, 246)"
            border = "rgba(52, 211, 153, 190)"
        else:
            background = "rgba(15, 21, 33, 242)"
            border = "rgba(255, 255, 255, 24)"
        self._card.setStyleSheet(
            f"""
            QFrame#OverlayCard {{
                background: {background};
                border: 1px solid {border};
                border-radius: 18px;
            }}
            """
        )

    # ------------------------------------------------------------------ window
    def _present(self) -> None:
        self._hide_timer.stop()
        self._stop_animations()
        if not self.isVisible():
            self._position()
            self.setWindowOpacity(0.0)
            self.show()
        if self.windowOpacity() < 0.99:
            self._fade_in = QPropertyAnimation(self, b"windowOpacity", self)
            self._fade_in.setDuration(140)
            self._fade_in.setStartValue(self.windowOpacity())
            self._fade_in.setEndValue(1.0)
            self._fade_in.setEasingCurve(QEasingCurve.Type.OutCubic)
            self._fade_in.start()
        if not self.config.click_through:
            self.raise_()

    def fade_out(self) -> None:
        if not self.isVisible():
            return
        self._stop_animations()
        self._fade_out = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_out.setDuration(220)
        self._fade_out.setStartValue(self.windowOpacity())
        self._fade_out.setEndValue(0.0)
        self._fade_out.setEasingCurve(QEasingCurve.Type.InCubic)
        self._fade_out.finished.connect(self._after_fade_out)
        self._fade_out.start()

    def _after_fade_out(self) -> None:
        if self.windowOpacity() <= 0.05:
            self.hide()
            self._state = "hidden"

    def _stop_animations(self) -> None:
        if self._fade_in is not None:
            self._fade_in.stop()
        if self._fade_out is not None:
            self._fade_out.stop()

    def _position(self) -> None:
        if self._user_moved:
            return
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x = area.center().x() - self.width() // 2
        y = area.bottom() - self.height() - 8
        self.move(max(area.left(), x), max(area.top(), y))

    def _apply_click_through(self, enabled: bool) -> None:
        flags = self.windowFlags()
        if enabled:
            flags |= Qt.WindowType.WindowTransparentForInput
        else:
            flags &= ~Qt.WindowType.WindowTransparentForInput
        if flags != self.windowFlags():
            was_visible = self.isVisible()
            opacity = self.windowOpacity()
            self.setWindowFlags(flags)
            if was_visible:
                self.show()
                self.setWindowOpacity(opacity)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, enabled)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._user_moved = True
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
