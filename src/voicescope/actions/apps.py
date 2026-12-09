"""Discover and launch installed Windows applications.

The catalog is built from the Start Menu, the UWP/Store app list and the
Windows App Paths registry.  It is cached for a short time; the agent can ask
for a refresh after installing a new application.
"""

from __future__ import annotations

import difflib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

CACHE_SECONDS = 120.0


class AppNotFoundError(RuntimeError):
    """The requested application could not be found."""


@dataclass(frozen=True)
class AppEntry:
    """One installed application."""

    name: str
    target: str
    source: str
    kind: str = "path"  # "path" | "shortcut" | "appid" | "protocol"

    @property
    def display(self) -> str:
        return self.name


_catalog_lock = threading.Lock()
_catalog: list[AppEntry] = []
_catalog_time = 0.0

_STOPWORDS = frozenset(
    {
        "the", "a", "an", "please", "open", "launch", "start", "run",
        "app", "application", "program",
        "close", "quit", "exit", "terminate", "shut", "kill",
    }
)


def normalize_app_name(name: str) -> str:
    """Clean a spoken name without replacing it with a fixed alias."""
    text = (name or "").strip().lower()
    text = re.sub(r"[^\w\s.+-]", " ", text)
    tokens = [token for token in text.split() if token not in _STOPWORDS]
    return re.sub(r"\s+", " ", " ".join(tokens)).strip()


def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _start_menu_dirs() -> list[Path]:
    program_data = Path(os.environ.get("ProgramData", r"C:\ProgramData"))
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming")))
    return [
        folder
        for folder in (
            program_data / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        )
        if folder.exists()
    ]


def _shortcut_apps() -> list[AppEntry]:
    apps: list[AppEntry] = []
    seen: set[str] = set()
    for folder in _start_menu_dirs():
        for shortcut in folder.rglob("*.lnk"):
            name = shortcut.stem.strip()
            key = _compact(name)
            if not key or key in seen:
                continue
            seen.add(key)
            apps.append(AppEntry(name, str(shortcut), "Start Menu", "shortcut"))
    return apps


def _windows_apps() -> list[AppEntry]:
    """Return UWP/Store and registered Start apps from Get-StartApps."""
    if sys.platform != "win32":
        return []
    command = (
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "
        "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
    )
    kwargs = {}
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            **kwargs,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("Could not enumerate Start apps: %s", exc)
        return []
    if completed.returncode != 0 or not completed.stdout.strip():
        log.warning("Get-StartApps failed: %s", completed.stderr.strip()[:300])
        return []
    try:
        payload = json.loads(completed.stdout)
    except ValueError as exc:
        log.warning("Could not parse Get-StartApps output: %s", exc)
        return []
    if isinstance(payload, dict):
        payload = [payload]
    apps: list[AppEntry] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").strip()
        app_id = str(item.get("AppID") or "").strip()
        if not name or not app_id:
            continue
        apps.append(AppEntry(name, app_id, "Windows apps", "appid"))
    return apps


def _app_path_apps() -> list[AppEntry]:
    """Read executable paths registered under App Paths."""
    if sys.platform != "win32":
        return []
    try:
        import winreg
    except ImportError:
        return []
    roots = [
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths"),
    ]
    apps: list[AppEntry] = []
    for root, subkey in roots:
        try:
            parent = winreg.OpenKey(root, subkey)
        except OSError:
            continue
        with parent:
            for index in range(winreg.QueryInfoKey(parent)[0]):
                try:
                    name = winreg.EnumKey(parent, index)
                    with winreg.OpenKey(parent, name) as entry:
                        target, _kind = winreg.QueryValueEx(entry, "")
                except OSError:
                    continue
                target = str(target).strip().strip('"')
                if not target:
                    continue
                display = re.sub(r"\.exe$", "", name, flags=re.IGNORECASE)
                apps.append(AppEntry(display, target, "App Paths", "path"))
    return apps


def _system_fallbacks() -> list[AppEntry]:
    """A few Windows tools that are always present but may not be listed."""
    if sys.platform != "win32":
        return []
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    system32 = windir / "System32"
    return [
        AppEntry("Notepad", str(system32 / "notepad.exe"), "system", "path"),
        AppEntry("Calculator", str(system32 / "calc.exe"), "system", "path"),
        AppEntry("Paint", str(system32 / "mspaint.exe"), "system", "path"),
        AppEntry("File Explorer", str(windir / "explorer.exe"), "system", "path"),
        AppEntry("Command Prompt", str(system32 / "cmd.exe"), "system", "path"),
        AppEntry("Task Manager", str(system32 / "Taskmgr.exe"), "system", "path"),
        AppEntry("Settings", "ms-settings:", "system", "protocol"),
    ]


def discover_applications(*, force: bool = False) -> list[AppEntry]:
    """Return installed apps from all available sources (cached)."""
    global _catalog, _catalog_time
    with _catalog_lock:
        if not force and _catalog and time.monotonic() - _catalog_time < CACHE_SECONDS:
            return list(_catalog)

        entries: list[AppEntry] = []
        entries.extend(_shortcut_apps())
        entries.extend(_app_path_apps())
        # Windows apps include UWP Calculator/Notepad and Store apps. If a
        # Start-menu shortcut already exists, the shortcut is preferred.
        entries.extend(_windows_apps())
        entries.extend(_system_fallbacks())

        unique: dict[str, AppEntry] = {}
        for entry in entries:
            key = _compact(entry.name)
            if not key:
                continue
            current = unique.get(key)
            if current is None or _source_priority(entry) > _source_priority(current):
                unique[key] = entry
        _catalog = sorted(unique.values(), key=lambda item: item.name.lower())
        _catalog_time = time.monotonic()
        log.info("Application catalog: %d apps", len(_catalog))
        return list(_catalog)


def _source_priority(entry: AppEntry) -> int:
    return {"Start Menu": 3, "App Paths": 2, "system": 1, "Windows apps": 0}.get(entry.source, 0)


def _score(query: str, name: str) -> float:
    q = _compact(query)
    n = _compact(name)
    if not q or not n:
        return 0.0
    if q == n:
        return 1.0
    if n.startswith(q):
        return 0.94
    if q in n or n in q:
        return 0.88
    q_tokens = set(query.lower().split())
    n_tokens = set(name.lower().split())
    overlap = len(q_tokens & n_tokens) / max(1, len(q_tokens))
    ratio = difflib.SequenceMatcher(None, q, n).ratio()
    return max(ratio, 0.55 + 0.35 * overlap)


def find_applications(
    query: str = "",
    *,
    limit: int = 15,
    refresh: bool = False,
) -> list[tuple[AppEntry, float]]:
    """Search the installed application catalog."""
    apps = discover_applications(force=refresh)
    clean = normalize_app_name(query)
    if not clean:
        return [(entry, 1.0) for entry in apps[: max(1, limit)]]
    scored = [(entry, _score(clean, entry.name)) for entry in apps]
    scored = [(entry, score) for entry, score in scored if score >= 0.66]
    scored.sort(key=lambda item: (-item[1], item[0].name.lower()))
    return scored[: max(1, limit)]


def resolve_application(name: str, *, refresh: bool = False) -> AppEntry:
    """Find the installed application that best matches a spoken name."""
    clean = normalize_app_name(name)
    if not clean:
        raise AppNotFoundError("No application name was given.")
    matches = find_applications(clean, limit=5, refresh=refresh)
    if not matches and not refresh:
        # Cover an app installed after the last catalog scan.
        matches = find_applications(clean, limit=5, refresh=True)
    if not matches or matches[0][1] < 0.70:
        suggestions = ", ".join(entry.name for entry, _ in find_applications(clean, limit=5))
        hint = f" Closest installed apps: {suggestions}." if suggestions else ""
        raise AppNotFoundError(
            f"Application '{name}' was not found in the installed application catalog.{hint}"
        )
    entry, score = matches[0]
    log.info("Resolved application %r -> %s (%.2f, %s)", name, entry.name, score, entry.source)
    return entry


def launch_application(
    name: str,
    *,
    startfile: Callable[[str], None] | None = None,
    runner: Callable[[list[str]], object] | None = None,
    refresh: bool = False,
) -> AppEntry:
    """Resolve and launch an installed application."""
    entry = resolve_application(name, refresh=refresh)
    start = startfile or getattr(os, "startfile", None)
    run = runner or subprocess.Popen

    if entry.kind == "appid":
        if sys.platform != "win32":
            raise AppNotFoundError("Launching Windows apps is only supported on Windows.")
        run(["explorer.exe", f"shell:AppsFolder\\{entry.target}"])
        log.info("Launched Windows app: %s (%s)", entry.name, entry.target)
        return entry

    if start is None:
        raise AppNotFoundError("Launching applications is only supported on Windows.")
    try:
        start(entry.target)
    except OSError as exc:
        raise AppNotFoundError(
            f"Could not start '{name}' ({entry.target}): {exc}"
        ) from exc
    log.info("Launched application: %s -> %s (%s)", name, entry.target, entry.source)
    return entry
