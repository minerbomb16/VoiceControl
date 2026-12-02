"""Tiny download helper used for local models."""

from __future__ import annotations

import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

ProgressCallback = Callable[[int, int], None]

USER_AGENT = "VoiceScope/0.1 (+https://github.com/snakers4/silero-vad)"


class DownloadError(RuntimeError):
    pass


def download_file(
    url: str,
    destination: Path,
    *,
    progress: ProgressCallback | None = None,
    timeout: float = 60.0,
) -> Path:
    """Download ``url`` to ``destination`` atomically.

    ``progress`` receives ``(downloaded_bytes, total_bytes)``; the total is 0
    when the server does not report a Content-Length.
    """
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_name(destination.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            with tmp.open("wb") as handle:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    handle.write(chunk)
                    downloaded += len(chunk)
                    if progress:
                        progress(downloaded, total)
            if total and downloaded < total:
                raise DownloadError(
                    f"Incomplete download: {downloaded} of {total} bytes"
                )
        if downloaded == 0:
            raise DownloadError("The server returned an empty file")
        os.replace(tmp, destination)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        tmp.unlink(missing_ok=True)
        raise DownloadError(f"Could not download {url}: {exc}") from exc
    return destination
