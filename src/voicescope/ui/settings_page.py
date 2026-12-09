"""Settings page: microphone, VAD, Whisper and overlay."""

from __future__ import annotations

import os
from copy import deepcopy

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..audio.devices import InputDevice, default_input_label, list_input_devices
from ..config import AppConfig
from . import theme
from .widgets import Card, SliderField, divider, field_block, make_button

MODEL_CHOICES = (
    ("small.en", "small.en — English-only, recommended (≈460 MB)"),
    ("base.en", "base.en — English-only, fast (≈145 MB)"),
    ("tiny.en", "tiny.en — English-only, fastest (≈75 MB)"),
    ("medium.en", "medium.en — English-only, high accuracy (≈1.5 GB)"),
    ("distil-large-v3", "distil-large-v3 — English-only, very accurate (≈1.5 GB)"),
    ("large-v3-turbo", "large-v3-turbo — English, best accuracy, slower (≈1.6 GB)"),
    ("small", "small — multilingual (≈460 MB)"),
    ("base", "base — multilingual (≈145 MB)"),
    ("tiny", "tiny — multilingual (≈75 MB)"),
    ("medium", "medium — multilingual (≈1.5 GB)"),
    ("large-v3", "large-v3 — multilingual (≈3 GB)"),
)

LANGUAGE_CHOICES = (
    ("en", "English"),
    ("pl", "Polish"),
    ("de", "German"),
    ("auto", "Detect automatically"),
)

PARTIAL_MODEL_CHOICES = (
    ("tiny.en", "tiny.en — fastest preview"),
    ("base.en", "base.en — recommended preview"),
    ("small.en", "small.en — accurate preview, slower"),
    ("tiny", "tiny — multilingual"),
    ("base", "base — multilingual"),
)

COMPUTE_CHOICES = (
    ("int8", "int8 — CPU, fastest"),
    ("float32", "float32 — CPU, precise"),
    ("float16", "float16 — GPU"),
    ("int8_float16", "int8_float16 — GPU, efficient"),
)


def _spin(
    minimum: int,
    maximum: int,
    value: int,
    suffix: str = " ms",
    step: int = 50,
) -> QSpinBox:
    box = QSpinBox()
    box.setRange(minimum, maximum)
    box.setSingleStep(step)
    box.setValue(value)
    box.setSuffix(suffix)
    box.setAccelerated(True)
    box.setFixedHeight(34)
    return box


def _combo(choices, current) -> QComboBox:
    combo = QComboBox()
    for value, label in choices:
        combo.addItem(label, value)
    index = combo.findData(current)
    combo.setCurrentIndex(max(0, index))
    combo.setFixedHeight(34)
    return combo


def _grid(*blocks: QWidget, columns: int = 2) -> QGridLayout:
    grid = QGridLayout()
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(14)
    for index, block in enumerate(blocks):
        grid.addWidget(block, index // columns, index % columns)
    for column in range(columns):
        grid.setColumnStretch(column, 1)
    return grid


class SettingsPage(QWidget):
    saved = pyqtSignal(object)
    warmupRequested = pyqtSignal(object)
    voicePageRequested = pyqtSignal()
    controlTestRequested = pyqtSignal()
    controlAgentTestRequested = pyqtSignal()
    note = pyqtSignal(str)

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self._config = deepcopy(config)
        self._devices: list[InputDevice] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 8, 8)
        layout.setSpacing(16)

        layout.addWidget(self._build_microphone_card())
        layout.addWidget(self._build_noise_card())
        layout.addWidget(self._build_detection_card())
        layout.addWidget(self._build_transcription_card())
        layout.addWidget(self._build_control_card())
        layout.addWidget(self._build_output_card())
        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        outer.addWidget(self._build_footer())

        self.load_config(config)
        self._update_energy_state()

    # ------------------------------------------------------------------ cards
    def _build_microphone_card(self) -> Card:
        card = Card(
            "Microphone",
            "Audio is always processed as mono 16 kHz — the format required by Silero VAD and Whisper.",
        )
        device_row = QHBoxLayout()
        device_row.setSpacing(8)
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(280)
        self.device_combo.setFixedHeight(34)
        self.device_combo.currentIndexChanged.connect(self._device_changed)
        self.refresh_button = make_button("Refresh", "ghost")
        self.refresh_button.setToolTip("Read the input device list again")
        self.refresh_button.clicked.connect(
            lambda: self.refresh_devices(self.current_config())
        )
        device_row.addWidget(self.device_combo, 1)
        device_row.addWidget(self.refresh_button)

        block = QWidget()
        block_layout = QVBoxLayout(block)
        block_layout.setContentsMargins(0, 0, 0, 0)
        block_layout.setSpacing(6)
        title = QLabel("Input device")
        title.setStyleSheet(f"color: {theme.TEXT_SOFT}; font-size: 12.5px;")
        block_layout.addWidget(title)
        block_layout.addLayout(device_row)
        self.device_hint = QLabel("")
        self.device_hint.setObjectName("Faint")
        block_layout.addWidget(self.device_hint)
        card.body().addWidget(block)

        self.gain = SliderField(
            "Input gain",
            -24,
            24,
            0,
            step=1,
            suffix=" dB",
            hint="Raise it if speech is too quiet. Too much gain can clip the audio.",
        )
        card.body().addWidget(self.gain)
        return card

    def _build_noise_card(self) -> Card:
        card = Card(
            "Noise filtering",
            "A gate before the VAD rejects low-level background noise. "
            "Steady noise is then reduced before speaker checking and transcription.",
        )
        self.noise_enabled = QCheckBox("Enable adaptive noise gate and noise reduction")
        self.noise_enabled.setChecked(self._config.noise.enabled)
        self.noise_enabled.toggled.connect(self._update_noise_state)
        card.body().addWidget(self.noise_enabled)

        self.noise_highpass = SliderField(
            "High-pass filter",
            0,
            200,
            self._config.noise.highpass_hz,
            step=10,
            suffix=" Hz",
            hint="Removes low rumble and handling noise. 80 Hz is a good default.",
        )
        self.noise_margin = SliderField(
            "Gate margin above noise floor",
            0,
            15,
            self._config.noise.gate_margin_db,
            step=0.5,
            scale=10,
            decimals=1,
            suffix=" dB",
            hint="Higher values reject more background noise but may clip very quiet speech.",
        )
        self.noise_floor = SliderField(
            "Absolute noise floor",
            -80,
            -20,
            self._config.noise.absolute_floor_dbfs,
            step=1,
            suffix=" dBFS",
            hint="Frames below this level never start a phrase.",
        )
        self.noise_strength = SliderField(
            "Noise reduction strength",
            0,
            1,
            self._config.noise.denoise_strength,
            step=0.05,
            scale=100,
            decimals=0,
            suffix="%",
            hint="Spectral reduction applied to the final audio before Whisper.",
        )
        card.body().addLayout(
            _grid(
                self.noise_highpass,
                self.noise_margin,
                self.noise_floor,
                self.noise_strength,
            )
        )
        return card

    def _build_detection_card(self) -> Card:
        card = Card(
            "Speech detection",
            "Silero VAD detects speech locally. The start threshold opens a phrase; the end threshold and silence close it.",
        )
        engine_row = QHBoxLayout()
        engine_row.setSpacing(16)
        self.engine_combo = _combo(
            (
                ("silero", "Silero VAD — neural (recommended)"),
                ("energy", "Energy detector — no model"),
            ),
            self._config.vad.engine,
        )
        self.engine_combo.setMinimumWidth(280)
        self.engine_combo.currentIndexChanged.connect(self._update_energy_state)
        engine_row.addWidget(
            field_block(
                "Detection engine",
                self.engine_combo,
                "Silero runs offline after a one-time model download (~2 MB).",
            ),
            2,
        )
        self.threshold = SliderField(
            "Speech start threshold",
            0.05,
            0.95,
            self._config.vad.threshold,
            step=0.01,
            scale=100,
            decimals=2,
            hint="Higher values make it harder for sound to count as speech.",
        )
        self.end_threshold = SliderField(
            "Speech end threshold",
            0.01,
            0.95,
            self._config.vad.end_threshold,
            step=0.01,
            scale=100,
            decimals=2,
            hint="A lower threshold prevents sentences from being cut during pauses.",
        )
        self.threshold.valueChanged.connect(self._sync_thresholds)
        engine_row.addWidget(self.threshold, 3)
        engine_row.addWidget(self.end_threshold, 3)
        card.body().addLayout(engine_row)

        self.min_speech = _spin(50, 2000, self._config.vad.min_speech_ms)
        self.min_silence = _spin(100, 4000, self._config.vad.min_silence_ms)
        self.pre_roll = _spin(0, 2000, self._config.vad.pre_roll_ms)
        self.tail = _spin(0, 1000, self._config.vad.tail_ms)
        self.min_segment = _spin(100, 5000, self._config.vad.min_segment_ms)
        self.max_segment = _spin(1000, 60000, self._config.vad.max_segment_ms, step=500)
        card.body().addLayout(
            _grid(
                field_block(
                    "Minimum speech duration",
                    self.min_speech,
                    "Shorter sounds will not start a phrase.",
                ),
                field_block(
                    "Silence that ends a phrase",
                    self.min_silence,
                    "After this many ms of silence the phrase closes and the text is ready.",
                ),
                field_block(
                    "Pre-roll",
                    self.pre_roll,
                    "Audio from before detection, so the beginning is not cut.",
                ),
                field_block(
                    "Tail after speech",
                    self.tail,
                    "Extra audio after the last detected speech.",
                ),
                field_block(
                    "Minimum phrase duration",
                    self.min_segment,
                    "Shorter fragments are discarded.",
                ),
                field_block(
                    "Maximum phrase duration",
                    self.max_segment,
                    "Longer speech is split into chunks.",
                ),
            )
        )
        self.energy_threshold = SliderField(
            "Energy threshold (fallback mode)",
            -80,
            -5,
            self._config.vad.energy_threshold_db,
            step=1,
            suffix=" dB",
            hint="Only used by the energy detector. Lower = more sensitive.",
        )
        card.body().addWidget(self.energy_threshold)
        reset_row = QHBoxLayout()
        reset_row.addStretch(1)
        reset_vad = make_button("Restore recommended detection values", "ghost")
        reset_vad.clicked.connect(self._reset_vad)
        reset_row.addWidget(reset_vad)
        card.body().addLayout(reset_row)
        return card

    def _build_transcription_card(self) -> Card:
        card = Card(
            "Whisper transcription",
            "Text appears live as you speak. The model runs locally and is downloaded once.",
        )
        self.transcription_enabled = QCheckBox("Enable speech transcription")
        self.transcription_enabled.setChecked(self._config.transcription.enabled)
        self.live_preview = QCheckBox(
            "Show live text (partial results while speaking)"
        )
        self.live_preview.setChecked(self._config.transcription.live_preview)
        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(24)
        toggle_row.addWidget(self.transcription_enabled)
        toggle_row.addWidget(self.live_preview)
        toggle_row.addStretch(1)
        card.body().addLayout(toggle_row)

        self.model_combo = _combo(MODEL_CHOICES, self._config.transcription.model_size)
        self.model_combo.currentIndexChanged.connect(self._sync_model_language)
        self.language_combo = _combo(
            LANGUAGE_CHOICES, self._config.transcription.language
        )
        card.body().addLayout(
            _grid(
                field_block(
                    "Model",
                    self.model_combo,
                    "Larger model = better quality, slower processing. Models ending in "
                    ".en are English-only and more accurate for English commands.",
                ),
                field_block(
                    "Language",
                    self.language_combo,
                    "English is the default. Choose another language if needed.",
                ),
            )
        )
        self.device_combo_compute = _combo(
            (("cpu", "CPU"), ("cuda", "GPU (CUDA)")),
            self._config.transcription.device,
        )
        self.compute_combo = _combo(
            COMPUTE_CHOICES, self._config.transcription.compute_type
        )
        self.partial_model_combo = _combo(
            PARTIAL_MODEL_CHOICES, self._config.transcription.partial_model_size
        )
        self.beam_spin = _spin(
            1, 5, self._config.transcription.beam_size, suffix="", step=1
        )
        self.beam_spin.setToolTip("Larger beam = more accurate, but slower")
        card.body().addLayout(
            _grid(
                field_block("Device", self.device_combo_compute),
                field_block("Precision", self.compute_combo),
                field_block(
                    "Beam size",
                    self.beam_spin,
                    "Number of alternatives considered by the decoder (1–5).",
                ),
                columns=3,
            )
        )
        card.body().addWidget(
            field_block(
                "Live preview model",
                self.partial_model_combo,
                "Smaller model for partial text while speaking; the final command "
                "always uses the model above.",
            )
        )

        warm_row = QHBoxLayout()
        warm_row.setSpacing(12)
        self.warmup_button = make_button("Download / warm up model", "default")
        self.warmup_button.clicked.connect(self._request_warmup)
        self.model_status = QLabel("Model not loaded")
        self.model_status.setObjectName("Muted")
        self.model_status.setWordWrap(True)
        warm_row.addWidget(self.warmup_button)
        warm_row.addWidget(self.model_status, 1)
        card.body().addLayout(warm_row)

        self.transcription_enabled.toggled.connect(self._update_transcription_state)
        self.live_preview.toggled.connect(self._update_transcription_state)
        return card

    def _build_control_card(self) -> Card:
        card = Card(
            "Voice control",
            "Turn transcripts into actions on the Windows desktop.",
        )
        self.control_enabled = QCheckBox("Enable voice control")
        self.control_enabled.setChecked(self._config.control.enabled)
        card.body().addWidget(self.control_enabled)

        self.control_status = QLabel("Voice control: not started")
        self.control_status.setObjectName("Muted")
        self.control_status.setWordWrap(True)
        card.body().addWidget(self.control_status)

        self.control_local_url = QLineEdit(self._config.control.local_url)
        self.control_local_url.setPlaceholderText("http://localhost:11434/v1")
        self.control_local_url.setFixedHeight(34)
        self.control_local_model = QLineEdit(self._config.control.local_model)
        self.control_local_model.setPlaceholderText("e.g. llama3.2")
        self.control_local_model.setFixedHeight(34)
        self.control_hosted_url = QLineEdit(self._config.control.hosted_url)
        self.control_hosted_url.setPlaceholderText("https://openrouter.ai/api/v1")
        self.control_hosted_url.setFixedHeight(34)
        self.control_hosted_model = QLineEdit(self._config.control.hosted_model)
        self.control_hosted_model.setPlaceholderText("e.g. openai/gpt-4o-mini")
        self.control_hosted_model.setFixedHeight(34)
        self.control_max_steps = _spin(1, 60, self._config.control.max_steps, "", step=1)

        card.body().addLayout(
            _grid(
                field_block(
                    "Local model URL",
                    self.control_local_url,
                    "Ollama's OpenAI-compatible endpoint by default.",
                ),
                field_block(
                    "Local model name",
                    self.control_local_model,
                    "Install Ollama and run e.g. `ollama pull llama3.2`. Leave empty "
                    "to use only the hosted model.",
                ),
                field_block(
                    "Hosted model URL",
                    self.control_hosted_url,
                    "Any endpoint that supports OpenAI-style tool calling.",
                ),
                field_block(
                    "Hosted model name",
                    self.control_hosted_model,
                    "Leave empty when using only a local model.",
                ),
            )
        )
        api_key = os.environ.get("VOICESCOPE_API_KEY", "").strip()
        key_text = (
            "API key found in VOICESCOPE_API_KEY."
            if api_key
            else "VOICESCOPE_API_KEY is not set. For a hosted model, set it before "
            "launch, for example:  $env:VOICESCOPE_API_KEY=\"your-key\"; uv run voicescope"
        )
        self.control_key_status = QLabel(key_text)
        self.control_key_status.setObjectName("Faint")
        self.control_key_status.setWordWrap(True)
        card.body().addWidget(self.control_key_status)

        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(
            field_block(
                "Max agent steps",
                self.control_max_steps,
                "A safety limit for one request.",
            ),
            1,
        )
        self.control_test_button = make_button("Test backend (list windows)", "default")
        self.control_test_button.clicked.connect(self.controlTestRequested)
        self.agent_test_button = make_button("Test agent (model)", "default")
        self.agent_test_button.clicked.connect(self.controlAgentTestRequested)
        row.addWidget(self.control_test_button, 0)
        row.addWidget(self.agent_test_button, 0)
        card.body().addLayout(row)

        note = QLabel(
            "Built-in commands (mute, volume, list windows, screenshot, minimize, "
            "focus, next window, show desktop) work without a model. Opening apps "
            "and free-form requests use the model, which searches installed apps "
            "dynamically. Actions run without confirmation; Ctrl+Shift+Esc in the "
            "app stops the agent."
        )
        note.setObjectName("Faint")
        note.setWordWrap(True)
        card.body().addWidget(note)
        return card

    def set_control_status(self, text: str, tone: str = "muted") -> None:
        colors = {
            "muted": theme.MUTED,
            "success": theme.GREEN,
            "warning": theme.AMBER,
            "error": theme.RED,
        }
        self.control_status.setText(text)
        self.control_status.setStyleSheet(
            f"color: {colors.get(tone, theme.MUTED)}; font-size: 12px;"
        )

    def _build_output_card(self) -> Card:
        card = Card("Overlay", "On-screen feedback without stealing focus.")
        self.overlay_enabled = QCheckBox("Show the desktop overlay")
        self.overlay_enabled.setChecked(self._config.overlay.enabled)
        self.overlay_transcript = QCheckBox("Show live text in the overlay")
        self.overlay_transcript.setChecked(self._config.overlay.show_transcript)
        self.overlay_click = QCheckBox("Clicks pass through the overlay")
        self.overlay_click.setChecked(self._config.overlay.click_through)
        overlay_row = QHBoxLayout()
        overlay_row.setSpacing(24)
        overlay_row.addWidget(self.overlay_enabled)
        overlay_row.addWidget(self.overlay_transcript)
        overlay_row.addWidget(self.overlay_click)
        overlay_row.addStretch(1)
        card.body().addLayout(overlay_row)

        self.final_highlight = _spin(
            500,
            3000,
            self._config.voice.final_highlight_ms,
            " ms",
            step=100,
        )
        card.body().addWidget(
            field_block(
                "Green completion duration",
                self.final_highlight,
                "How long completed text stays highlighted before it disappears.",
            )
        )

        card.body().addWidget(divider())
        voice_row = QHBoxLayout()
        voice_row.setSpacing(10)
        voice_hint = QLabel(
            "The voice profile, filter sensitivity and match test live in "
            "the My voice tab."
        )
        voice_hint.setObjectName("Muted")
        voice_hint.setWordWrap(True)
        voice_button = make_button("Go to voice profile", "default")
        voice_button.clicked.connect(self.voicePageRequested)
        voice_row.addWidget(voice_hint, 1)
        voice_row.addWidget(voice_button)
        card.body().addLayout(voice_row)
        return card

    def _build_footer(self) -> QWidget:
        footer = QWidget()
        row = QHBoxLayout(footer)
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(10)
        self.footer_hint = QLabel("Settings are applied when you save them.")
        self.footer_hint.setObjectName("Muted")
        reset = make_button("Restore defaults", "ghost")
        reset.clicked.connect(self._reset_all)
        save = make_button("Save settings", "primary")
        save.setMinimumWidth(170)
        save.clicked.connect(self._save)
        row.addWidget(self.footer_hint, 1)
        row.addWidget(reset)
        row.addWidget(save)
        return footer

    # ------------------------------------------------------------------- data
    def load_config(self, config: AppConfig) -> None:
        self._config = deepcopy(config)
        self.refresh_devices(select=config)
        self.gain.set_value(config.audio.gain_db)
        self.noise_enabled.setChecked(config.noise.enabled)
        self.noise_highpass.set_value(config.noise.highpass_hz)
        self.noise_margin.set_value(config.noise.gate_margin_db)
        self.noise_floor.set_value(config.noise.absolute_floor_dbfs)
        self.noise_strength.set_value(config.noise.denoise_strength)
        index = self.engine_combo.findData(config.vad.engine)
        self.engine_combo.setCurrentIndex(max(0, index))
        self.threshold.set_value(config.vad.threshold)
        self.end_threshold.set_value(config.vad.end_threshold)
        self.min_speech.setValue(config.vad.min_speech_ms)
        self.min_silence.setValue(config.vad.min_silence_ms)
        self.pre_roll.setValue(config.vad.pre_roll_ms)
        self.tail.setValue(config.vad.tail_ms)
        self.min_segment.setValue(config.vad.min_segment_ms)
        self.max_segment.setValue(config.vad.max_segment_ms)
        self.energy_threshold.set_value(config.vad.energy_threshold_db)
        self.transcription_enabled.setChecked(config.transcription.enabled)
        self.live_preview.setChecked(config.transcription.live_preview)
        self.model_combo.setCurrentIndex(
            max(0, self.model_combo.findData(config.transcription.model_size))
        )
        self.language_combo.setCurrentIndex(
            max(0, self.language_combo.findData(config.transcription.language))
        )
        self.device_combo_compute.setCurrentIndex(
            max(0, self.device_combo_compute.findData(config.transcription.device))
        )
        self.compute_combo.setCurrentIndex(
            max(0, self.compute_combo.findData(config.transcription.compute_type))
        )
        self.beam_spin.setValue(config.transcription.beam_size)
        self.partial_model_combo.setCurrentIndex(
            max(0, self.partial_model_combo.findData(config.transcription.partial_model_size))
        )
        self.overlay_enabled.setChecked(config.overlay.enabled)
        self.overlay_transcript.setChecked(config.overlay.show_transcript)
        self.overlay_click.setChecked(config.overlay.click_through)
        self.final_highlight.setValue(config.voice.final_highlight_ms)
        self.control_enabled.setChecked(config.control.enabled)
        self.control_local_url.setText(config.control.local_url)
        self.control_local_model.setText(config.control.local_model)
        self.control_hosted_url.setText(config.control.hosted_url)
        self.control_hosted_model.setText(config.control.hosted_model)
        self.control_max_steps.setValue(config.control.max_steps)
        self._update_energy_state()
        self._update_noise_state()
        self._update_transcription_state()
        self._sync_model_language()

    def current_config(self) -> AppConfig:
        cfg = deepcopy(self._config)
        data = self.device_combo.currentData() or {"default": True}
        if data.get("default"):
            cfg.audio.use_default_device = True
            cfg.audio.device_index = -1
            cfg.audio.device_name = ""
        else:
            cfg.audio.use_default_device = False
            cfg.audio.device_index = int(data.get("index", -1))
            cfg.audio.device_name = str(data.get("name", ""))
        cfg.audio.gain_db = self.gain.value()
        cfg.noise.enabled = self.noise_enabled.isChecked()
        cfg.noise.highpass_hz = int(round(self.noise_highpass.value()))
        cfg.noise.gate_margin_db = self.noise_margin.value()
        cfg.noise.absolute_floor_dbfs = self.noise_floor.value()
        cfg.noise.denoise_strength = self.noise_strength.value()
        cfg.vad.engine = str(self.engine_combo.currentData() or "silero")
        cfg.vad.threshold = self.threshold.value()
        cfg.vad.end_threshold = min(self.end_threshold.value(), cfg.vad.threshold)
        cfg.vad.min_speech_ms = self.min_speech.value()
        cfg.vad.min_silence_ms = self.min_silence.value()
        cfg.vad.pre_roll_ms = self.pre_roll.value()
        cfg.vad.tail_ms = self.tail.value()
        cfg.vad.min_segment_ms = self.min_segment.value()
        cfg.vad.max_segment_ms = self.max_segment.value()
        cfg.vad.energy_threshold_db = self.energy_threshold.value()
        cfg.transcription.enabled = self.transcription_enabled.isChecked()
        cfg.transcription.live_preview = self.live_preview.isChecked()
        cfg.transcription.model_size = str(self.model_combo.currentData() or "small.en")
        cfg.transcription.partial_model_size = str(
            self.partial_model_combo.currentData() or "base.en"
        )
        cfg.transcription.language = str(self.language_combo.currentData() or "en")
        cfg.transcription.device = str(self.device_combo_compute.currentData() or "cpu")
        cfg.transcription.compute_type = str(self.compute_combo.currentData() or "int8")
        cfg.transcription.beam_size = self.beam_spin.value()
        cfg.overlay.enabled = self.overlay_enabled.isChecked()
        cfg.overlay.show_transcript = self.overlay_transcript.isChecked()
        cfg.overlay.click_through = self.overlay_click.isChecked()
        cfg.voice.final_highlight_ms = self.final_highlight.value()
        cfg.control.enabled = self.control_enabled.isChecked()
        cfg.control.local_url = self.control_local_url.text().strip()
        cfg.control.local_model = self.control_local_model.text().strip()
        cfg.control.hosted_url = self.control_hosted_url.text().strip()
        cfg.control.hosted_model = self.control_hosted_model.text().strip()
        cfg.control.max_steps = self.control_max_steps.value()
        cfg.normalize()
        return cfg

    # ---------------------------------------------------------------- actions
    def refresh_devices(self, select: AppConfig | None = None) -> None:
        select = select or self._config
        self._devices = list_input_devices()
        self.device_combo.blockSignals(True)
        self.device_combo.clear()
        self.device_combo.addItem(default_input_label(), {"default": True})
        for device in self._devices:
            self.device_combo.addItem(
                device.label,
                {
                    "default": False,
                    "index": device.index,
                    "name": device.name,
                    "host": device.host_api,
                    "channels": device.channels,
                    "rate": device.default_rate,
                },
            )
        if not select.audio.use_default_device:
            target = None
            for i in range(1, self.device_combo.count()):
                data = self.device_combo.itemData(i) or {}
                if (
                    data.get("index") == select.audio.device_index
                    and data.get("name") == select.audio.device_name
                ):
                    target = i
                    break
            if target is None:
                for i in range(1, self.device_combo.count()):
                    data = self.device_combo.itemData(i) or {}
                    if data.get("name") == select.audio.device_name:
                        target = i
                        break
            self.device_combo.setCurrentIndex(target or 0)
        else:
            self.device_combo.setCurrentIndex(0)
        self.device_combo.blockSignals(False)
        count = len(self._devices)
        self.device_hint.setText(
            f"Found {count} audio input(s)." if count else "No audio input found."
        )

    def _device_changed(self) -> None:
        data = self.device_combo.currentData() or {}
        if data.get("default"):
            self.device_hint.setText("The system default device is selected.")
        else:
            self.device_hint.setText(
                f"API: {data.get('host', '?')} · native sample rate: "
                f"{data.get('rate', '?')} Hz · channels: {data.get('channels', '?')} · ID: {data.get('index')}"
            )

    def _save(self) -> None:
        cfg = self.current_config()
        self._config = cfg
        self.saved.emit(cfg)
        self.footer_hint.setText("Settings saved.")
        self.footer_hint.setStyleSheet(f"color: {theme.GREEN};")
        QTimer.singleShot(
            3500,
            lambda: (
                self.footer_hint.setText("Settings are applied when you save them."),
                self.footer_hint.setStyleSheet(""),
            ),
        )

    def _request_warmup(self) -> None:
        cfg = self.current_config()
        self.set_model_busy(True, "Preparing model…")
        self.warmupRequested.emit(cfg.transcription)

    def set_model_busy(self, busy: bool, text: str = "") -> None:
        self.warmup_button.setEnabled(not busy)
        if text:
            self.model_status.setText(text)

    def set_model_ready(self, text: str) -> None:
        self.set_model_busy(False, text)
        self.model_status.setStyleSheet(f"color: {theme.GREEN};")

    def set_model_error(self, text: str) -> None:
        self.set_model_busy(False, text)
        self.model_status.setStyleSheet(f"color: {theme.RED};")

    def sync_voice_config(self, voice) -> None:
        """Keep internal config in sync when My voice changes settings."""
        from copy import deepcopy

        self._config.voice = deepcopy(voice)

    def _reset_vad(self) -> None:
        defaults = AppConfig().vad
        self.engine_combo.setCurrentIndex(max(0, self.engine_combo.findData(defaults.engine)))
        self.threshold.set_value(defaults.threshold)
        self.end_threshold.set_value(defaults.end_threshold)
        self.min_speech.setValue(defaults.min_speech_ms)
        self.min_silence.setValue(defaults.min_silence_ms)
        self.pre_roll.setValue(defaults.pre_roll_ms)
        self.tail.setValue(defaults.tail_ms)
        self.min_segment.setValue(defaults.min_segment_ms)
        self.max_segment.setValue(defaults.max_segment_ms)
        self.energy_threshold.set_value(defaults.energy_threshold_db)
        self._update_energy_state()
        self.footer_hint.setText("Recommended detection values restored — save your changes.")
        self.footer_hint.setStyleSheet(f"color: {theme.AMBER};")

    def _reset_all(self) -> None:
        self.load_config(AppConfig())
        self._config = AppConfig()
        self.set_control_status("Voice control: not started")
        self.footer_hint.setText("Defaults restored — click Save settings.")
        self.footer_hint.setStyleSheet(f"color: {theme.AMBER};")

    def _sync_thresholds(self) -> None:
        if self.end_threshold.value() > self.threshold.value():
            self.end_threshold.set_value(self.threshold.value())

    def _update_energy_state(self) -> None:
        energy = str(self.engine_combo.currentData() or "silero") == "energy"
        self.energy_threshold.setEnabled(energy)
        self.energy_threshold.setToolTip(
            "" if energy else "This parameter is only used by the energy detector."
        )

    def _update_noise_state(self) -> None:
        enabled = self.noise_enabled.isChecked()
        for widget in (
            self.noise_highpass,
            self.noise_margin,
            self.noise_floor,
            self.noise_strength,
        ):
            widget.setEnabled(enabled)

    def _update_transcription_state(self) -> None:
        enabled = self.transcription_enabled.isChecked()
        english_only = str(self.model_combo.currentData() or "").endswith(".en")
        for widget in (
            self.live_preview,
            self.model_combo,
            self.language_combo,
            self.device_combo_compute,
            self.compute_combo,
            self.partial_model_combo,
            self.beam_spin,
            self.warmup_button,
        ):
            widget.setEnabled(enabled)
        self.live_preview.setEnabled(enabled)
        self.language_combo.setEnabled(enabled and not english_only)
        if not enabled:
            self.model_status.setText("Transcription is disabled.")
        elif self.model_status.text().startswith("Transcription is disabled"):
            self.model_status.setText("Model not loaded")

    def _sync_model_language(self) -> None:
        english_only = str(self.model_combo.currentData() or "").endswith(".en")
        if english_only:
            index = self.language_combo.findData("en")
            if index >= 0:
                self.language_combo.setCurrentIndex(index)
        self._update_transcription_state()
