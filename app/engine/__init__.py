"""Modular download engine package (types, options, post-processing, executor)."""

from app.engine.executor import DownloadEngine
from app.engine.options import (
    build_cookie_options,
    build_download_options,
    build_extract_options,
    build_format_selector,
    find_ffmpeg,
    find_js_runtime,
    has_ejs_solver,
    is_playlist_url,
    is_supported_url,
    render_output_template,
)
from app.engine.types import (
    DiskSpaceError,
    DownloadCancelled,
    DownloadProgress,
    DownloadResult,
    DownloadThrottled,
    FFmpegInfo,
    YtDlpLogCapture,
)

__all__ = [
    "DiskSpaceError",
    "DownloadCancelled",
    "DownloadEngine",
    "DownloadProgress",
    "DownloadResult",
    "DownloadThrottled",
    "FFmpegInfo",
    "YtDlpLogCapture",
    "build_cookie_options",
    "build_download_options",
    "build_extract_options",
    "build_format_selector",
    "find_ffmpeg",
    "find_js_runtime",
    "has_ejs_solver",
    "is_playlist_url",
    "is_supported_url",
    "render_output_template",
]
