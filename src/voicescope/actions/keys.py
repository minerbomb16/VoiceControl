"""Translate key names into the syntax pywinauto's ``send_keys`` expects.

Modifiers come from the pywinauto documentation: ``+`` is Shift, ``^`` is Ctrl
and ``%`` is Alt. Special keys are written in braces, such as ``{ENTER}``.
"""

from __future__ import annotations

_MODIFIERS = {"shift": "+", "ctrl": "^", "alt": "%"}
_SPECIAL = {
    "enter": "{ENTER}", "tab": "{TAB}", "escape": "{ESC}", "esc": "{ESC}",
    "space": "{SPACE}", "backspace": "{BACK}", "delete": "{DEL}", "insert": "{INS}",
    "home": "{HOME}", "end": "{END}", "pageup": "{PGUP}", "pagedown": "{PGDN}",
    "up": "{UP}", "down": "{DOWN}", "left": "{LEFT}", "right": "{RIGHT}",
    "win": "{LWIN}", "printscreen": "{PRTSC}",
}
_ESCAPED = {"{": "{{}", "}": "{}}", "^": "{^}", "%": "{%}", "+": "{+}", "~": "{~}"}
_LETTER = {"a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l", "m",
           "n", "o", "p", "q", "r", "s", "t", "u", "v", "w", "x", "y", "z",
           "0", "1", "2", "3", "4", "5", "6", "7", "8", "9"}


def to_key_string(keys: list[str]) -> str:
    """Build the key string for a list of key names.

    ``["type", "some text"]`` types the text literally. Reserved characters in
    the text are escaped, so typed text can never press a key.
    """
    if not keys:
        raise ValueError("No keys given.")
    if keys[0] == "type":
        text = keys[1] if len(keys) > 1 else ""
        return "".join(_ESCAPED.get(char, char) for char in text)
    parts: list[str] = []
    for name in keys:
        lowered = name.lower()
        if lowered in _MODIFIERS:
            parts.append(_MODIFIERS[lowered])
        elif lowered in _SPECIAL:
            parts.append(_SPECIAL[lowered])
        elif lowered in _LETTER:
            parts.append(lowered)
        elif lowered.startswith("f") and lowered[1:].isdigit() and 1 <= int(lowered[1:]) <= 24:
            parts.append("{" + lowered.upper() + "}")
        else:
            raise ValueError(f"Unknown key '{name}'.")
    return "".join(parts)
