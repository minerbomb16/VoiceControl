"""Filesystem locations used by the application.

Everything the app writes (config, models, voice profile, logs) lives in one
per-user directory so the project folder can stay read-only / disposable.

The application never stores speech recordings. Only the mathematical voice
embedding (a vector of floats) is persisted.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME


def _base_data_dir() -> Path:
    """Return the per-user data directory for the current platform."""
    if sys.platform == "win32":
        root = os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA")
        if root:
            return Path(root) / APP_NAME
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_NAME.lower()
    return Path.home() / ".local" / "share" / APP_NAME.lower()


DATA_DIR = _base_data_dir()
CONFIG_PATH = DATA_DIR / "config.json"
VOICE_PROFILE_PATH = DATA_DIR / "voice_profile.json"
MODELS_DIR = DATA_DIR / "models"
LOGS_DIR = DATA_DIR / "logs"
SILERO_MODEL_PATH = MODELS_DIR / "silero_vad.onnx"
SPEAKER_MODEL_PATH = MODELS_DIR / "speaker_embedding.onnx"


def ensure_dirs() -> None:
    """Create the application directories if they do not exist."""
    for path in (DATA_DIR, MODELS_DIR, LOGS_DIR):
        path.mkdir(parents=True, exist_ok=True)


def human_path(path: Path | str) -> str:
    """Shorten a path for display in the UI."""
    try:
        return str(Path(path).relative_to(DATA_DIR))
    except ValueError:
        return str(path)
