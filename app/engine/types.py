"""Download engine exceptions, result models, and yt-dlp log capture."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

_PLAYLIST_INDEX_TOKEN = re.compile(r"%\(playlist_index\)(0?\d*d|s)")
_SUBTITLE_ERROR_RE = re.compile(
    r"(unable\s+to\s+download\s+video\s+subtitles|timedtext|subtitles?\s+failed|"
    r"did\s+not\s+get\s+any\s+data\s+blocks.*sub|could\s+not\s+download.*sub)",
    re.IGNORECASE,
)

class DownloadCancelled(Exception):
    """Raised cooperatively from progress hooks when user pauses or stops."""


class DownloadThrottled(Exception):
    """Raised cooperatively when sustained low-speed throttling is detected."""


class DiskSpaceError(Exception):
    """Raised before filling the disk to zero during a large video download."""


@dataclass
class FFmpegInfo:
    path: str
    source: str


@dataclass
class DownloadProgress:
    percent: float = 0.0
    speed_bps: float = 0.0
    eta_seconds: int | None = None
    downloaded_bytes: int = 0
    total_bytes: int = 0
    status: str = "downloading"
    filename: str = ""
    stage: str = ""


@dataclass
class DownloadResult:
    success: bool
    skipped_archive: bool = False
    cancelled: bool = False
    throttled: bool = False
    file_path: str = ""
    file_size_bytes: int = 0
    error_message: str = ""
    warning_message: str = ""
    embedded_subtitle_count: int = 0
    used_recovery: bool = False
    warnings: list[str] = field(default_factory=list)


class YtDlpLogCapture:
    """Collects warnings and errors emitted by yt-dlp for accurate classification."""

    def __init__(self, on_message: Callable[[str, str], None] | None = None) -> None:
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self._on_message = on_message

    def debug(self, msg: str) -> None:
        text = str(msg or "")
        if "has already been recorded in the archive" in text:
            self.warnings.append(text)

    def info(self, msg: str) -> None:
        self.debug(msg)

    def warning(self, msg: str) -> None:
        text = str(msg or "").strip()
        if text:
            self.warnings.append(text)
            if self._on_message:
                self._on_message("warning", text)

    def error(self, msg: str) -> None:
        text = str(msg or "").strip()
        if text:
            self.errors.append(text)
            if self._on_message:
                self._on_message("error", text)

    @property
    def combined_diagnostics(self) -> str:
        parts = self.errors + self.warnings
        return "\n".join(parts[-8:])
