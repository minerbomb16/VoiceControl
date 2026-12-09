from __future__ import annotations

import pytest

from voicescope.actions.keys import to_key_string
from voicescope.actions.paths import choose_path


def test_keys_are_sent_as_one_combination() -> None:
    assert to_key_string(["ctrl", "s"]) == "^s"
    assert to_key_string(["ctrl", "shift", "t"]) == "^+t"
    assert to_key_string(["alt", "f4"]) == "%{F4}"
    assert to_key_string(["enter"]) == "{ENTER}"
    assert to_key_string(["win", "d"]) == "{LWIN}d"


def test_typed_text_is_escaped_so_it_cannot_press_keys() -> None:
    """Braces are pywinauto's syntax for special keys, so they are escaped."""
    assert to_key_string(["type", "a{b}c^d"]) == "a{{}b{}}c{^}d"
    assert to_key_string(["type", "5% done"]) == "5{%} done"
    assert to_key_string(["type", "x+y"]) == "x{+}y"


def test_unknown_key_name_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown key"):
        to_key_string(["ctrl", "detach"])


@pytest.mark.parametrize(
    ("direct", "accessibility", "expected"),
    [
        (True, False, "direct"),
        (False, True, "accessibility"),
        (False, False, "coordinates"),
    ],
)
def test_path_priority_direct_then_accessibility_then_coordinates(
    direct: bool, accessibility: bool, expected: str
) -> None:
    assert choose_path(direct=direct, accessibility=accessibility) == expected


def test_direct_interface_wins_even_when_the_others_are_available() -> None:
    assert choose_path(direct=True, accessibility=True) == "direct"


def test_setting_volume_also_unmutes_the_sound() -> None:
    """Otherwise a volume command appears to do nothing while muted."""
    from voicescope.actions.windows import WindowsDesktop

    class Endpoint:
        def __init__(self) -> None:
            self.scalar = 0.0
            self.muted = True

        def SetMasterVolumeLevelScalar(self, scalar, _context) -> None:
            self.scalar = scalar

        def SetMute(self, muted, _context) -> None:
            self.muted = muted

    desktop = object.__new__(WindowsDesktop)
    desktop._volume = Endpoint()

    desktop.set_volume(50)

    assert desktop._volume.scalar == 0.5
    assert desktop._volume.muted is False
