"""Reusable custom widgets: cards, meters, waveform, gauge, fields."""

from __future__ import annotations

import math
from collections import deque

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import theme


# --------------------------------------------------------------------- helpers
def make_button(text: str, variant: str = "default", parent=None) -> QPushButton:
    button = QPushButton(text, parent)
    button.setProperty("variant", variant)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if variant == "nav":
        button.setCheckable(True)
    return button


def muted_label(text: str, object_name: str = "Muted") -> QLabel:
    label = QLabel(text)
    label.setObjectName(object_name)
    label.setWordWrap(True)
    return label


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    return line


class Card(QFrame):
    """Rounded panel with an optional title/subtitle header."""

    def __init__(
        self,
        title: str = "",
        subtitle: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(20, 18, 20, 18)
        self._layout.setSpacing(12)
        self.header_layout: QHBoxLayout | None = None
        if title:
            self.add_header(title, subtitle)

    def add_header(self, title: str, subtitle: str = "") -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        text_col.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setObjectName("Muted")
            subtitle_label.setWordWrap(True)
            text_col.addWidget(subtitle_label)
        row.addLayout(text_col, 1)
        self.header_layout = row
        self._layout.addLayout(row)
        return row

    def body(self) -> QVBoxLayout:
        return self._layout

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self._layout.addWidget(widget, stretch)
        return widget


class BrandMark(QWidget):
    def __init__(self, size: int = 34, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.width(), self.height())
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0.0, QColor(theme.ACCENT))
        gradient.setColorAt(1.0, QColor(theme.PURPLE))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(gradient)
        painter.drawRoundedRect(rect, 10, 10)

        painter.setBrush(QColor("#FFFFFF"))
        heights = (0.28, 0.52, 0.78, 0.46, 0.24)
        bar_width = max(2.0, self.width() * 0.07)
        gap = bar_width * 0.85
        total = len(heights) * bar_width + (len(heights) - 1) * gap
        x = (self.width() - total) / 2.0
        for factor in heights:
            bar_height = self.height() * factor
            y = (self.height() - bar_height) / 2.0
            painter.drawRoundedRect(
                QRectF(x, y, bar_width, bar_height), bar_width / 2, bar_width / 2
            )
            x += bar_width + gap


class StatePill(QLabel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StatePill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_state("idle", "Bezczynny")

    def set_state(self, state: str, text: str | None = None) -> None:
        if text is not None:
            self.setText(text)
        self.setProperty("state", state)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


# ------------------------------------------------------------------- metering
class LevelMeter(QWidget):
    """Horizontal RMS meter with peak hold."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(16)
        self.setMaximumHeight(16)
        self._level = -120.0
        self._peak = -120.0
        self._target = -120.0
        self._peak_target = -120.0
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_level(self, rms_db: float, peak_db: float) -> None:
        self._target = float(rms_db)
        self._peak_target = max(float(peak_db), self._peak_target - 0.6)

    def reset(self) -> None:
        self._target = -120.0
        self._peak_target = -120.0

    def _tick(self) -> None:
        # Fast attack, slower release keeps the meter readable.
        if self._target > self._level:
            self._level += (self._target - self._level) * 0.55
        else:
            self._level += (self._target - self._level) * 0.16
        self._peak += (self._peak_target - self._peak) * 0.08
        if abs(self._target - self._level) > 0.5 or abs(self._peak - self._level) > 0.5:
            self.update()

    @staticmethod
    def _norm(db: float) -> float:
        return max(0.0, min(1.0, (db + 60.0) / 60.0))

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 2, self.width(), self.height() - 4)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.BG_ALT))
        painter.drawRoundedRect(rect, 4, 4)

        value = self._norm(self._level)
        if value > 0.002:
            fill = QRectF(rect.left(), rect.top(), max(4.0, rect.width() * value), rect.height())
            gradient = QLinearGradient(rect.left(), 0, rect.right(), 0)
            gradient.setColorAt(0.0, QColor(theme.ACCENT))
            gradient.setColorAt(0.55, QColor(theme.CYAN))
            gradient.setColorAt(0.82, QColor(theme.AMBER))
            gradient.setColorAt(1.0, QColor(theme.RED))
            painter.setBrush(gradient)
            painter.drawRoundedRect(fill, 4, 4)

        peak_x = rect.left() + rect.width() * self._norm(self._peak)
        if self._peak > -59:
            painter.setPen(QPen(QColor(255, 255, 255, 190), 2))
            painter.drawLine(
                QPointF(peak_x, rect.top() + 1),
                QPointF(peak_x, rect.bottom() - 1),
            )


class WaveformView(QWidget):
    """Rolling level history, mirrored around the centre line."""

    def __init__(
        self,
        max_points: int = 210,
        *,
        compact: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._levels: deque[tuple[float, bool]] = deque(maxlen=max_points)
        self._compact = compact
        self._active = False
        self.setMinimumHeight(54 if compact else 120)
        if not compact:
            self.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )

    def push_level(self, rms_db: float, is_speech: bool) -> None:
        self._levels.append((rms_db, is_speech))
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.update()

    def clear(self) -> None:
        self._levels.clear()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0, 0, self.width(), self.height())
        if not self._compact:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.BG_ALT))
            painter.drawRoundedRect(rect, 10, 10)
            painter.setPen(QPen(QColor(theme.BORDER_SOFT), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)

        inner = rect.adjusted(10 if not self._compact else 1, 8, -10, -8)
        centre_y = inner.center().y()
        painter.setPen(QPen(QColor(theme.BORDER), 1, Qt.PenStyle.DotLine))
        painter.drawLine(
            QPointF(inner.left(), centre_y), QPointF(inner.right(), centre_y)
        )

        if not self._levels:
            painter.setPen(QColor(theme.FAINT))
            font = QFont(theme.FONT_FAMILY)
            font.setPixelSize(12)
            painter.setFont(font)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No signal")
            return

        count = max(1, self._levels.maxlen or len(self._levels))
        slot = inner.width() / count
        bar_width = max(1.5, slot * 0.62)
        painter.setPen(Qt.PenStyle.NoPen)
        start_index = count - len(self._levels)
        for index, (db, speech) in enumerate(self._levels):
            x = inner.left() + (start_index + index) * slot + (slot - bar_width) / 2
            amplitude = max(0.015, min(1.0, (db + 60.0) / 58.0))
            half = (inner.height() / 2 - 2) * amplitude
            if speech:
                color = QColor(theme.CYAN)
                color.setAlpha(235)
            elif self._active:
                color = QColor(theme.ACCENT)
                color.setAlpha(155)
            else:
                color = QColor(theme.FAINT)
                color.setAlpha(110)
            painter.setBrush(color)
            painter.drawRoundedRect(
                QRectF(x, centre_y - half, bar_width, max(2.0, half * 2)),
                bar_width / 2,
                bar_width / 2,
            )


class ArcGauge(QWidget):
    """270° arc showing the current speech probability."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(128, 128)
        self._value = 0.0
        self._target = 0.0
        self.threshold = 0.5
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_value(self, value: float) -> None:
        self._target = max(0.0, min(1.0, float(value)))

    def set_threshold(self, value: float) -> None:
        self.threshold = max(0.0, min(1.0, float(value)))
        self.update()

    def reset(self) -> None:
        self._target = 0.0

    def _tick(self) -> None:
        if abs(self._target - self._value) > 0.004:
            self._value += (self._target - self._value) * 0.28
            self.update()
        elif self._value != self._target:
            self._value = self._target
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(10, 10, self.width() - 20, self.height() - 20)
        start_angle = 225 * 16
        span = -270 * 16

        pen = QPen(QColor(theme.BORDER), 9)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, start_angle, span)

        if self._value > 0.003:
            color = theme.CYAN if self._value >= self.threshold else theme.ACCENT
            pen = QPen(QColor(color), 9)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawArc(rect, start_angle, int(span * self._value))

        # Threshold tick.
        angle = math.radians(225 - 270 * self.threshold)
        cx, cy = rect.center().x(), rect.center().y()
        radius = rect.width() / 2 - 1
        outer = QPointF(cx + math.cos(angle) * (radius + 3), cy - math.sin(angle) * (radius + 3))
        inner = QPointF(cx + math.cos(angle) * (radius - 8), cy - math.sin(angle) * (radius - 8))
        painter.setPen(QPen(QColor(theme.AMBER), 2))
        painter.drawLine(inner, outer)

        painter.setPen(QColor(theme.TEXT))
        font = QFont(theme.FONT_FAMILY)
        font.setPixelSize(24)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.drawText(
            rect.adjusted(0, 4, 0, 0),
            Qt.AlignmentFlag.AlignCenter,
            f"{self._value * 100:.0f}%",
        )
        painter.setPen(QColor(theme.MUTED))
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.drawText(
            rect.adjusted(0, 40, 0, 0),
            Qt.AlignmentFlag.AlignCenter,
            "P(speech)",
        )


# --------------------------------------------------------------------- banner
class Spinner(QWidget):
    """Small rotating arc used as a busy indicator."""

    def __init__(self, size: int = 20, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._running = False
        self._timer = QTimer(self)
        self._timer.setInterval(70)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def set_running(self, running: bool) -> None:
        self._running = running
        if running:
            self.show()
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()
            self.hide()
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 24) % 360
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._running:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(2.5, 2.5, self.width() - 5, self.height() - 5)
        pen = QPen(QColor(theme.BORDER), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, 0, 360 * 16)
        pen = QPen(QColor(theme.ACCENT_BRIGHT), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, -self._angle * 16, 100 * 16)


class Banner(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Banner")
        self.setProperty("kind", "info")
        self.setVisible(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 10, 10)
        row.setSpacing(10)
        self._icon = QLabel("i")
        self._icon.setFixedWidth(16)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._icon.setStyleSheet(
            f"color: {theme.ACCENT_BRIGHT}; font-weight: 700; font-size: 13px;"
        )
        self._text = QLabel("")
        self._text.setWordWrap(True)
        self._text.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 12px;")
        self._close = QPushButton("×")
        self._close.setProperty("variant", "ghost")
        self._close.setFixedSize(24, 24)
        self._close.setCursor(Qt.CursorShape.PointingHandCursor)
        self._close.clicked.connect(self.dismiss)
        row.addWidget(self._icon)
        row.addWidget(self._text, 1)
        row.addWidget(self._close)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

    def show_message(
        self, text: str, kind: str = "info", timeout_ms: int = 0
    ) -> None:
        colours = {
            "info": (theme.ACCENT_BRIGHT, "i"),
            "success": (theme.GREEN, "✓"),
            "warning": (theme.AMBER, "!"),
            "error": (theme.RED, "!"),
        }
        color, icon = colours.get(kind, colours["info"])
        self._icon.setText(icon)
        self._icon.setStyleSheet(
            f"color: {color}; font-weight: 700; font-size: 13px;"
        )
        self._text.setText(text)
        self.setProperty("kind", kind)
        self.style().unpolish(self)
        self.style().polish(self)
        self.setVisible(True)
        self._timer.stop()
        if timeout_ms:
            self._timer.start(timeout_ms)

    def dismiss(self) -> None:
        self._timer.stop()
        self.setVisible(False)


# ---------------------------------------------------------------------- fields
class SliderField(QWidget):
    valueChanged = pyqtSignal(float)

    def __init__(
        self,
        title: str,
        minimum: float,
        maximum: float,
        value: float,
        *,
        step: float = 1.0,
        scale: float = 1.0,
        decimals: int = 0,
        suffix: str = "",
        hint: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._scale = scale
        self._decimals = decimals
        self._suffix = suffix
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(8)
        label = QLabel(title)
        label.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 12.5px;")
        self._value_label = QLabel()
        self._value_label.setObjectName("Value")
        self._value_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        header.addWidget(label, 1)
        header.addWidget(self._value_label)
        layout.addLayout(header)
        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(round(minimum * scale), round(maximum * scale))
        self._slider.setSingleStep(max(1, round(step * scale)))
        self._slider.setPageStep(max(1, round((maximum - minimum) * scale / 10)))
        self._slider.setValue(round(value * scale))
        self._slider.valueChanged.connect(self._on_slider)
        layout.addWidget(self._slider)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setObjectName("Faint")
            hint_label.setWordWrap(True)
            layout.addWidget(hint_label)
        self._on_slider(self._slider.value())

    def _on_slider(self, raw: int) -> None:
        value = raw / self._scale
        self._value_label.setText(f"{value:.{self._decimals}f}{self._suffix}")
        self.valueChanged.emit(float(value))

    def value(self) -> float:
        return self._slider.value() / self._scale

    def set_value(self, value: float) -> None:
        self._slider.setValue(round(value * self._scale))


def field_block(title: str, widget: QWidget, hint: str = "") -> QWidget:
    block = QWidget()
    layout = QVBoxLayout(block)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    label = QLabel(title)
    label.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 12.5px;")
    layout.addWidget(label)
    layout.addWidget(widget)
    if hint:
        hint_label = QLabel(hint)
        hint_label.setObjectName("Faint")
        hint_label.setWordWrap(True)
        layout.addWidget(hint_label)
    return block


def chip(text: str, accent: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName("ChipAccent" if accent else "Chip")
    return label
