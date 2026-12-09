"""Tests for the dynamic installed-application catalog."""

from __future__ import annotations

import sys

import pytest

from voicescope.actions.apps import (
    AppNotFoundError,
    discover_applications,
    find_applications,
    launch_application,
    normalize_app_name,
    resolve_application,
)

requires_windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.mark.parametrize(
    ("spoken", "clean"),
    [
        ("open the calculator", "calculator"),
        ("Please launch Note Pad", "note pad"),
        ("start spotify", "spotify"),
        ("  Google   Chrome  ", "google chrome"),
    ],
)
def test_spoken_names_are_cleaned_but_not_replaced(spoken: str, clean: str) -> None:
    assert normalize_app_name(spoken) == clean


@requires_windows
def test_catalog_contains_installed_apps() -> None:
    apps = discover_applications(force=True)
    assert apps
    names = {entry.name.lower() for entry in apps}
    assert any("calculator" in name or "notepad" in name for name in names)


@requires_windows
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("calculator", "calculator"),
        ("caraculator", "calculator"),
        ("note pad", "notepad"),
        ("google chrome", "chrome"),
    ],
)
def test_search_handles_misheard_names(query: str, expected: str) -> None:
    matches = find_applications(query, limit=5, refresh=True)
    assert matches
    assert expected in matches[0][0].name.lower()


@requires_windows
def test_resolution_returns_a_launch_target() -> None:
    entry = resolve_application("caraculator", refresh=True)
    assert entry.target
    assert "calc" in entry.name.lower() or "calculator" in entry.name.lower()


@requires_windows
def test_unknown_application_raises_with_closest_names() -> None:
    with pytest.raises(AppNotFoundError, match="not found"):
        resolve_application("definitely not an installed application xyz", refresh=True)


@requires_windows
def test_launch_uses_the_resolved_target_without_starting_anything() -> None:
    opened: list[str] = []
    launched: list[list[str]] = []

    def runner(args: list[str]) -> None:
        launched.append(args)

    entry = launch_application(
        "calc", startfile=opened.append, runner=runner, refresh=True
    )
    assert "calc" in entry.name.lower() or "calculator" in entry.name.lower()
    assert opened or launched
