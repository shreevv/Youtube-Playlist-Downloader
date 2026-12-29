"""Application paths and local logging configuration."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import sys

from app.models import AppSettings

_data_dir_override: Path | None = None


def set_data_dir_override(path: str | Path | None) -> Path | None:
    """Override the writable data directory (used with --data-dir)."""
    global _data_dir_override
    if path is None or not str(path).strip():
        _data_dir_override = None
        return None
    resolved = Path(path).expanduser().resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    _data_dir_override = resolved
    return resolved


def get_data_dir_override() -> Path | None:
    """Return the explicit --data-dir override, if any."""
    return _data_dir_override


def is_frozen() -> bool:
    """Return True when running from a PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def get_app_dir() -> Path:
    """Return the application root directory (project root or exe directory)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_data_dir() -> Path:
    """Return the writable local offline data directory (portable-first)."""
    if _data_dir_override is not None:
        _data_dir_override.mkdir(parents=True, exist_ok=True)
        return _data_dir_override

    app_dir = get_app_dir()
    local_data = app_dir / "data"
    if not is_frozen():
        local_data.mkdir(parents=True, exist_ok=True)
        return local_data

    # Portable mode when running as EXE: store data next to EXE if writable.
    try:
        local_data.mkdir(parents=True, exist_ok=True)
        probe = local_data / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return local_data
    except OSError:
        fallback = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "YouTubePlaylistDownloader"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_db_path() -> Path:
    return get_data_dir() / "downloader.db"


def get_default_archive_path() -> Path:
    return get_data_dir() / "archive.txt"


def get_log_path() -> Path:
    logs_dir = get_data_dir() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir / "app.log"


def get_default_download_dir() -> Path:
    base = Path.home() / "Downloads"
    if not base.exists():
        base = get_app_dir()
    target = base / "YouTube Downloader"
    return target


def resolve_archive_path(settings: AppSettings) -> Path:
    if settings.archive_file and settings.archive_file.strip():
        p = Path(settings.archive_file.strip()).expanduser()
    else:
        p = get_default_archive_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def resolve_download_dir(settings: AppSettings) -> Path:
    if settings.download_dir and settings.download_dir.strip():
        p = Path(settings.download_dir.strip()).expanduser()
    else:
        p = get_default_download_dir()
    p.mkdir(parents=True, exist_ok=True)
    return p


_INVALID_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_folder_name(name: str, fallback: str = "Playlist") -> str:
    """Make a playlist title safe as a Windows directory name."""
    cleaned = _INVALID_WIN_CHARS.sub(" ", name or "").strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return fallback
    # Guard against Windows reserved device names.
    if cleaned.upper() in {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        cleaned = f"_{cleaned}"
    return cleaned[:100].strip(" .") or fallback


def configure_logging(level: int = logging.INFO) -> Path:
    """Configure rotating file + console logging safely without duplicate handlers."""
    log_file = get_log_path()
    root = logging.getLogger("yt_downloader")
    if root.handlers:
        return log_file

    root.setLevel(level)
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(logging.INFO)
    root.addHandler(stream_handler)
    return log_file
