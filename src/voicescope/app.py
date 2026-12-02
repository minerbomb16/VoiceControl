"""Application bootstrap."""

from __future__ import annotations

import ctypes
import logging
import sys
from logging.handlers import RotatingFileHandler

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

from . import APP_NAME, __version__, paths
from .config import AppConfig
from .ui import theme
from .ui.main_window import MainWindow, app_icon

log = logging.getLogger(__name__)


def setup_logging() -> None:
    paths.ensure_dirs()
    root = logging.getLogger()
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s  %(levelname)-7s  %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        paths.LOGS_DIR / "voicescope.log",
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setFormatter(formatter)
    root.addHandler(file_handler)
    root.addHandler(stream_handler)


def main() -> int:
    setup_logging()
    log.info("Uruchamianie %s %s", APP_NAME, __version__)
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "VoiceScope.App.0.1"
            )
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("VoiceScope")
    app.setStyle("Fusion")
    app.setFont(QFont(theme.FONT_FAMILY, 9))
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(app_icon())

    paths.ensure_dirs()
    config = AppConfig.load()
    try:
        config.save()
    except OSError as exc:
        log.warning("Could not save configuration: %s", exc)

    window = MainWindow(config)
    window.show()

    exit_code = app.exec()
    log.info("Closed %s (exit code %s)", APP_NAME, exit_code)
    return exit_code
