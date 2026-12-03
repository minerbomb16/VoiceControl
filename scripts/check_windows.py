"""Check the Windows desktop actions one by one.

Run this on Windows, with the app closed, from the project folder:

    uv sync --extra control
    .venv\\Scripts\\python scripts\\check_windows.py

Each action prints OK or the error it raised. Nothing is changed on disk.
The script sets the volume, so remember the level you had before.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from voicescope.actions.windows import DesktopUnavailable, WindowsDesktop  # noqa: E402


def check(name: str, action) -> None:
    try:
        result = action()
    except Exception as exc:
        print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
        return
    print(f"OK    {name}: {result}")


def main() -> int:
    try:
        desktop = WindowsDesktop()
    except DesktopUnavailable as exc:
        print(f"Cannot start: {exc}")
        return 1

    check("list windows", lambda: len(desktop.list_windows()))
    check("read volume", desktop.get_volume)
    check("set volume to 30", lambda: desktop.set_volume(30))
    time.sleep(0.3)
    check("read volume again", desktop.get_volume)
    check("mute", lambda: desktop.set_muted(True))
    check("unmute", lambda: desktop.set_muted(False))
    check("launch notepad", lambda: desktop.launch("notepad"))
    time.sleep(2.0)
    check("focus notepad", lambda: desktop.focus_window("Notepad"))
    check("read controls of notepad", lambda: len(desktop.read_controls("Notepad")))
    check("type into notepad", lambda: desktop.type_into_control("Notepad", "Text Editor", "hello"))
    check("press ctrl+a", lambda: desktop.press("^a"))
    check("screenshot", lambda: desktop.screenshot("screenshot_check.png"))
    check("close notepad", lambda: desktop.close_window("Notepad"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
