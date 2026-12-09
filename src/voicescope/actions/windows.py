"""Windows desktop backend.

Every method talks to the real operating system. This module cannot be
exercised on a machine without a Windows desktop, so it has no unit tests
here. Run ``scripts/check_windows.py`` on Windows to confirm each action.

Libraries (Windows only, see the optional ``control`` dependency group):
``pycaw`` for volume, ``pywinauto`` for keyboard, windows and the
accessibility tree, ``Pillow`` and ``mss`` for screenshots.
"""

from __future__ import annotations

import difflib
import logging
import os
import re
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

    def check_dependencies(self) -> None:
        """Fail early with a clear message when an action package is missing."""
        for module in ("pywinauto", "pywinauto.keyboard", "pycaw.pycaw", "mss", "PIL.Image"):
            _require(module)

    # ------------------------------------------------------------- audio
    def _endpoint(self) -> Any:
        if self._volume is None:
            pycaw = _require("pycaw.pycaw")
            self._volume = pycaw.AudioUtilities.GetSpeakers().EndpointVolume
        return self._volume

    def set_volume(self, level: int) -> None:
        """Set the master volume (percentage) and make sure sound is unmuted."""
        endpoint = self._endpoint()
        endpoint.SetMasterVolumeLevelScalar(float(level) / 100.0, None)
        # Changing the volume while muted otherwise looks like a no-op.
        endpoint.SetMute(False, None)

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
    def launch(self, name: str) -> str:
        """Focus an already-running app, otherwise start it."""
        from .apps import launch_application

        _entry, candidates = self._matching_windows(name)
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            _score, window, title = candidates[0]
            try:
                try:
                    window.restore()
                except Exception:
                    pass
                window.set_focus()
                log.info("Focused existing application window: %s", title)
                return _entry.display if _entry else name
            except Exception as exc:
                log.warning("Could not focus existing window %r: %s", title, exc)
                # Do not open a second instance just because focusing failed.
                return _entry.display if _entry else name
        target = launch_application(name)
        return target.display

    # ----------------------------------------------------------- windows
    def _desktop(self) -> Any:
        return _require("pywinauto").Desktop(backend="uia")

    def _matching_windows(
        self, name: str
    ) -> tuple[Any | None, list[tuple[float, Any, str]]]:
        """Return windows that appear to belong to the named application."""
        from .apps import AppNotFoundError, normalize_app_name, resolve_application

        try:
            entry = resolve_application(name)
            wanted = {normalize_app_name(name), normalize_app_name(entry.name)}
        except AppNotFoundError:
            # Portable apps may be running without being registered in the
            # catalog; still try to match their windows.
            entry = None
            wanted = {normalize_app_name(name)}
        wanted = {item.replace(" ", "") for item in wanted if item}
        try:
            import psutil
        except ImportError:
            psutil = None

        own_pid = os.getpid()
        candidates: list[tuple[float, Any, str]] = []
        for window in self._desktop().windows(visible_only=True):
            try:
                pid = int(window.process_id())
                if pid == own_pid:
                    continue
                title = window.window_text()
                process_name = ""
                if psutil is not None:
                    try:
                        process_name = psutil.Process(pid).name().lower()
                    except Exception:
                        process_name = ""
            except Exception:
                continue
            compact_title = re.sub(r"[^a-z0-9]", "", title.lower())
            compact_process = re.sub(r"[^a-z0-9]", "", process_name)
            score = 0.0
            for item in wanted:
                if not item:
                    continue
                if item == compact_title or item == compact_process:
                    score = max(score, 1.0)
                elif item in compact_title or item in compact_process:
                    score = max(score, 0.9)
                elif compact_title and compact_title in item:
                    score = max(score, 0.82)
                else:
                    score = max(
                        score,
                        difflib.SequenceMatcher(None, item, compact_title).ratio(),
                        difflib.SequenceMatcher(None, item, compact_process).ratio(),
                    )
            if score >= 0.74:
                candidates.append((score, window, title))
        return entry, candidates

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

    def close_application(self, name: str) -> str:
        """Close all visible windows that belong to an installed application."""
        from .apps import AppNotFoundError

        entry, candidates = self._matching_windows(name)
        if not candidates:
            raise AppNotFoundError(
                f"'{name}' is not running (no matching visible window was found)."
            )
        candidates.sort(key=lambda item: item[0], reverse=True)
        closed: list[str] = []
        for _score, window, title in candidates:
            try:
                window.close()
                closed.append(title or (entry.name if entry else name))
            except Exception as exc:
                log.warning("Could not close window %r: %s", title, exc)
        if not closed:
            raise AppNotFoundError(f"Could not close '{name}'.")
        return ", ".join(closed)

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
