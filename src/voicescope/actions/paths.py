"""Choose how an action reaches the desktop.

Order of preference, as described in ``research_control.md`` section 6.4:
1. a direct interface, when one exists for the action,
2. the accessibility tree, when the application exposes one,
3. screenshot coordinates, as the last resort.
"""

from __future__ import annotations


def choose_path(*, direct: bool, accessibility: bool) -> str:
    if direct:
        return "direct"
    if accessibility:
        return "accessibility"
    return "coordinates"
