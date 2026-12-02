"""About / help page."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import APP_NAME, __version__, paths
from . import theme
from .widgets import BrandMark, Card, make_button, muted_label


class AboutPage(QWidget):
    openPathRequested = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 8)
        layout.setSpacing(16)
        scroll.setWidget(content)
        outer.addWidget(scroll)

        hero = Card()
        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(BrandMark(56), 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(4)
        title = QLabel(f"{APP_NAME} {__version__}")
        title.setObjectName("HeroTitle")
        subtitle = QLabel(
            "Live speech-to-text with speaker filtering. Text grows as you speak, "
            "turns green when the phrase is complete, and disappears — ready to be "
            "handed off to further processes."
        )
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        text.addWidget(title)
        text.addWidget(subtitle)
        text.addSpacing(6)
        badges = QHBoxLayout()
        badges.setSpacing(6)
        for value in ("Silero VAD", "faster-whisper", "WeSpeaker", "PyQt6"):
            label = QLabel(value)
            label.setObjectName("ChipAccent")
            badges.addWidget(label)
        badges.addStretch(1)
        text.addLayout(badges)
        row.addLayout(text, 1)
        hero.body().addLayout(row)
        layout.addWidget(hero)

        privacy = Card(
            "Privacy",
            "This version stores no recordings and no transcript history.",
        )
        privacy.body().addWidget(
            muted_label(
                "• Audio is processed only in memory and discarded after transcription.\n"
                "• The voice profile is a single feature vector (embedding) saved in "
                "voice_profile.json. It cannot be used to recreate speech.\n"
                "• Text exists in the interface only until the phrase ends. After the "
                "green highlight it disappears; it is not stored.\n"
                "• Models are downloaded once and run locally. Audio never leaves "
                "your computer."
            )
        )
        layout.addWidget(privacy)

        pipeline = Card(
            "How it works",
            "The pipeline is fully local and focused on text.",
        )
        steps = (
            (
                "1",
                "Capture",
                "Microphone → mono 16 kHz, with optional gain.",
            ),
            (
                "2",
                "Speech detection",
                "Silero VAD scores every 32 ms. A phrase starts when speech is "
                "detected and closes after silence.",
            ),
            (
                "3",
                "Speaker filter",
                "The current speech embedding is compared with the profile. "
                "Other speakers never reach transcription.",
            ),
            (
                "4",
                "Live text",
                "About every 0.7 s Whisper updates the partial transcript, so text "
                "appears before the sentence ends.",
            ),
            (
                "5",
                "Completion",
                "When the phrase closes, the final text is produced, the card turns "
                "green, and the text disappears — ready for the next process.",
            ),
        )
        for number, heading, body in steps:
            step_row = QHBoxLayout()
            step_row.setSpacing(12)
            number_label = QLabel(number)
            number_label.setFixedSize(26, 26)
            number_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number_label.setStyleSheet(
                f"background: rgba(91,140,255,0.16); color: {theme.ACCENT_BRIGHT};"
                "border-radius: 13px; font-weight: 700; font-size: 12px;"
            )
            step_row.addWidget(number_label, 0, Qt.AlignmentFlag.AlignTop)
            step_text = QVBoxLayout()
            step_text.setSpacing(2)
            heading_label = QLabel(heading)
            heading_label.setStyleSheet(
                f"color: {theme.TEXT}; font-weight: 600; font-size: 13px;"
            )
            body_label = QLabel(body)
            body_label.setObjectName("Muted")
            body_label.setWordWrap(True)
            step_text.addWidget(heading_label)
            step_text.addWidget(body_label)
            step_row.addLayout(step_text, 1)
            pipeline.body().addLayout(step_row)
        layout.addWidget(pipeline)

        tips = Card("Tips", "How to get stable text and a reliable filter.")
        tips.body().addWidget(
            muted_label(
                "• Start by recording your voice profile in the My voice tab.\n"
                "• A filter threshold of 0.45–0.65 usually separates your voice well "
                "from others. If the filter rejects you, lower it; if it lets others "
                "through, raise it.\n"
                "• The match test lets you check the threshold without changing the "
                "profile.\n"
                "• If text appears late, choose a smaller Whisper model.\n"
                "• For English, base is a good balance; small gives better quality.\n"
                "• Completed text disappears automatically; set the highlight duration "
                "in Settings → Overlay."
            )
        )
        layout.addWidget(tips)

        paths_card = Card("Application data", "Configuration, profile vector, models and logs.")
        for label_text, path in (
            ("Data folder", paths.DATA_DIR),
            ("Voice profile", paths.VOICE_PROFILE_PATH),
            ("Models", paths.MODELS_DIR),
            ("Logs", paths.LOGS_DIR),
        ):
            path_row = QHBoxLayout()
            path_row.setSpacing(10)
            key = QLabel(label_text)
            key.setFixedWidth(110)
            key.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
            value = QLabel(str(path))
            value.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 12px;")
            value.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            open_button = make_button("Open", "ghost")
            open_button.clicked.connect(
                lambda checked=False, p=str(path): self.openPathRequested.emit(p)
            )
            path_row.addWidget(key)
            path_row.addWidget(value, 1)
            path_row.addWidget(open_button)
            paths_card.body().addLayout(path_row)
        layout.addWidget(paths_card)

        scope = Card("Scope", "What is included and what is not.")
        scope.body().addWidget(
            muted_label(
                "Included: speech detection, speaker filtering, live text, green "
                "completion, voice profile, settings and tests. Not included yet: "
                "sending text to downstream processes or an agent that performs "
                "actions on the computer. The disappearing text is the visual handoff "
                "point."
            )
        )
        layout.addWidget(scope)
        layout.addStretch(1)
