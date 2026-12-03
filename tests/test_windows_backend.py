from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

from voicescope.actions.windows import DesktopUnavailable, WindowsDesktop

SOURCE = Path(__file__).resolve().parents[1] / "src" / "voicescope" / "actions" / "windows.py"


def test_windows_backend_module_has_valid_syntax() -> None:
    """The backend cannot run here, so at least check that it parses."""
    ast.parse(SOURCE.read_text(encoding="utf-8"))


@pytest.mark.skipif(sys.platform == "win32", reason="runs only off Windows")
def test_backend_refuses_to_run_outside_windows() -> None:
    with pytest.raises(DesktopUnavailable, match="require Windows"):
        WindowsDesktop()


def test_every_public_method_has_a_docstring() -> None:
    """The backend is untested here; docstrings say what each call does."""
    for name in dir(WindowsDesktop):
        if name.startswith("_"):
            continue
        assert getattr(WindowsDesktop, name).__doc__, f"WindowsDesktop.{name} has no docstring"
