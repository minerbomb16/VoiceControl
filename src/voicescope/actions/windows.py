"""Windows desktop backend.

Every method talks to the real operating system. This module cannot be
exercised on a machine without a Windows desktop, so it has no unit tests
here. Run ``scripts/check_windows.py`` on Windows to confirm each action.

Libraries (Windows only, see the optional ``control`` dependency group):
``pycaw`` for volume, ``pywinauto`` for keyboard, windows and the
accessibility tree, ``Pillow`` and ``mss`` for screenshots.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from typing import Any

log = logging.getLogger(__name__)


class DesktopUnavailable(RuntimeError):
    """The desktop backend is missing or cannot be loaded."""


def _require(module: str) -> Any:
    try:
        return __import__(module, fromlist=["__name__"])
    except ImportError as exc:  # pragma: no cover - depends on the machine
        raise DesktopUnavailable(
            f"The '{module}' package is required for this action. "
            "Run: uv sync --extra control"
        ) from exc


class WindowsDesktop:
    """Perform actions on the Windows desktop."""

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise DesktopUnavailable(
                "Voice control actions require Windows. "
                f"This machine runs {sys.platform}."
            )
        self._volume: Any = None

    # ------------------------------------------------------------- audio
    def _endpoint(self) -> Any:
        if self._volume is None:
            pycaw = _require("pycaw.pycaw")
            self._volume = pycaw.AudioUtilities.GetSpeakers().EndpointVolume
        return self._volume

    def set_volume(self, level: int) -> None:
        """Set the master volume. ``level`` is a percentage from 0 to 100."""
        endpoint = self._endpoint()
        endpoint.SetMasterVolumeLevelScalar(float(level) / 100.0, None)

    def get_volume(self) -> int:
        """Return the master volume as a percentage from 0 to 100."""
        return int(round(self._endpoint().GetMasterVolumeLevelScalar() * 100))

    def set_muted(self, muted: bool) -> None:
        """Mute or unmute the sound."""
        self._endpoint().SetMute(bool(muted), None)

    def toggle_mute(self) -> bool:
        """Switch mute on or off and return the new state."""
        endpoint = self._endpoint()
        muted = not bool(endpoint.GetMute())
        endpoint.SetMute(muted, None)
        return muted

    # ---------------------------------------------------------- keyboard
    def press(self, key_string: str) -> None:
        """Send a key string in pywinauto syntax, for example ``^s``."""
        send_keys = _require("pywinauto.keyboard").send_keys
        send_keys(key_string, pause=0.02)

    # --------------------------------------------------------- programs
    def launch(self, name: str) -> None:
        """Start a program by name, as if typed into the Start menu."""
        subprocess.Popen(["cmd", "/c", "start", "", name], shell=False)

    # ----------------------------------------------------------- windows
    def _desktop(self) -> Any:
        return _require("pywinauto").Desktop(backend="uia")

    def list_windows(self) -> list[dict[str, str]]:
        """Return the title and class of every visible top-level window."""
        windows = []
        for window in self._desktop().windows(visible_only=True):
            try:
                windows.append({"title": window.window_text(), "class": window.class_name()})
            except Exception:  # a window may close while it is read
                continue
        return windows

    def focus_window(self, title: str) -> str:
        """Bring the first visible window whose title contains ``title`` to front."""
        escaped = "".join(ch if ch not in r".^$*+?{}[]\|()" else "\\" + ch for ch in title)
        window = self._desktop().window(title_re=f".*{escaped}.*", visible_only=True)
        window.set_focus()
        return window.window_text()

    def minimize_window(self, title: str) -> str:
        """Minimize the first visible window whose title contains ``title``."""
        escaped = "".join(ch if ch not in r".^$*+?{}[]\|()" else "\\" + ch for ch in title)
        window = self._desktop().window(title_re=f".*{escaped}.*", visible_only=True)
        window.minimize()
        return window.window_text()

    def close_window(self, title: str) -> str:
        """Ask the first visible window whose title contains ``title`` to close."""
        escaped = "".join(ch if ch not in r".^$*+?{}[]\|()" else "\\" + ch for ch in title)
        window = self._desktop().window(title_re=f".*{escaped}.*", visible_only=True)
        name = window.window_text()
        window.close()
        return name

    # ------------------------------------------------- accessibility tree
    def read_controls(self, title: str, limit: int = 200) -> list[dict[str, str]]:
        """List the controls of a window, with name, type and identifier."""
        escaped = "".join(ch if ch not in r".^$*+?{}[]\|()" else "\\" + ch for ch in title)
        window = self._desktop().window(title_re=f".*{escaped}.*", visible_only=True)
        controls = []
        for element in window.descendants()[:limit]:
            try:
                info = element.element_info
                controls.append({
                    "name": info.name or "",
                    "type": info.control_type or "",
                    "id": info.automation_id or "",
                    "class": info.class_name or "",
                })
            except Exception:
                continue
        return controls

    def invoke_control(self, title: str, name: str) -> str:
        """Activate a control by its visible name, without using coordinates."""
        escaped = "".join(ch if ch not in r".^$*+?{}[]\|()" else "\\" + ch for ch in title)
        window = self._desktop().window(title_re=f".*{escaped}.*", visible_only=True)
        control = window.child_window(title=name, visible_only=True).wrapper_object()
        control.invoke()
        return name

    def type_into_control(self, title: str, name: str, text: str) -> str:
        """Type ``text`` into a control of a window, located by its name."""
        escaped = "".join(ch if ch not in r".^$*+?{}[]\|()" else "\\" + ch for ch in title)
        window = self._desktop().window(title_re=f".*{escaped}.*", visible_only=True)
        control = window.child_window(title=name, visible_only=True).wrapper_object()
        control.type_keys(text, with_spaces=True, with_tabs=True)
        return name

    # -------------------------------------------------------- screenshot
    def screenshot(self, path: str) -> str:
        """Save a PNG of all monitors to ``path``."""
        mss = _require("mss")
        with mss.mss() as grabber:
            image = grabber.grab(grabber.monitors[0])
        pillow_image = _require("PIL.Image").frombytes("RGB", image.size, image.bgra, "raw", "BGRX")
        pillow_image.save(path)
        return path

    def click(self, x: int, y: int) -> None:
        """Click at screen coordinates. Last resort when nothing else works."""
        mouse = _require("pywinauto.mouse")
        mouse.click(button="left", coords=(int(x), int(y)))

    def wait(self, seconds: float) -> None:
        """Pause up to 30 seconds, to let an application react."""
        time.sleep(max(0.0, min(float(seconds), 30.0)))
