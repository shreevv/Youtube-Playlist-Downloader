"""Tool discovery (FFmpeg / Node / yt-dlp-ejs), URL helpers, and yt-dlp options."""

from __future__ import annotations

import logging
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.config import get_app_dir
from app.engine.types import _PLAYLIST_INDEX_TOKEN, _SUBTITLE_ERROR_RE, FFmpegInfo, YtDlpLogCapture
from app.models import AppSettings, BrowserCookieSource, QualityPreset, QueueItem

logger = logging.getLogger("yt_downloader.engine")

def find_ffmpeg(custom_path: str = "") -> FFmpegInfo | None:
    """Locate FFmpeg via custom path, system PATH, local bin, or imageio-ffmpeg."""
    candidates: list[tuple[Path, str]] = []
    if custom_path and custom_path.strip():
        cp = Path(custom_path.strip()).expanduser()
        if cp.is_dir():
            candidates.append((cp / "ffmpeg.exe", "Custom folder"))
            candidates.append((cp / "ffmpeg", "Custom folder"))
        else:
            candidates.append((cp, "Custom path"))

    for path, label in candidates:
        if path.is_file():
            return FFmpegInfo(path=str(path), source=label)

    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return FFmpegInfo(path=sys_ffmpeg, source="System PATH")

    app_dir = get_app_dir()
    for rel in ("bin/ffmpeg.exe", "ffmpeg.exe", "bin/ffmpeg"):
        local = app_dir / rel
        if local.is_file():
            return FFmpegInfo(path=str(local), source="Local app folder")

    try:
        import imageio_ffmpeg  # type: ignore

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and Path(bundled).is_file():
            return FFmpegInfo(path=str(bundled), source="Bundled (imageio-ffmpeg)")
    except Exception:
        pass

    return None


def find_js_runtime() -> dict[str, dict[str, str]] | None:
    """Detect installed JS runtime (deno/node) for modern yt-dlp YouTube extraction."""
    for runtime in ("deno", "node"):
        found = shutil.which(runtime)
        if found:
            return {runtime: {"path": found}}
    return None


def has_ejs_solver() -> bool:
    """Return True if the offline yt-dlp-ejs challenge solver package is installed."""
    try:
        import yt_dlp_ejs  # type: ignore  # noqa: F401

        return True
    except ImportError:
        return False


def is_supported_url(url: str) -> bool:
    """Validate that input looks like a YouTube HTTP(S) URL."""
    text = (url or "").strip()
    if not text:
        return False
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    allowed = (
        "youtube.com",
        "youtu.be",
        "youtube-nocookie.com",
    )
    return any(host == d or host.endswith("." + d) for d in allowed)


def is_playlist_url(url: str) -> bool:
    """Return True if the URL points to a playlist or video inside a playlist."""
    parsed = urlparse((url or "").strip())
    if parsed.path.rstrip("/").endswith("/playlist"):
        return True
    qs = parse_qs(parsed.query)
    return bool(qs.get("list"))


def build_format_selector(quality: str) -> str:
    """Translate a quality preset into a yt-dlp format selector string."""
    try:
        preset = QualityPreset(quality)
    except ValueError:
        preset = QualityPreset.Q_1080P

    if preset is QualityPreset.MP3:
        return "bestaudio/best"
    if preset is QualityPreset.BEST:
        return "bv*+ba/b"
    height_map = {
        QualityPreset.Q_2160P: 2160,
        QualityPreset.Q_1440P: 1440,
        QualityPreset.Q_1080P: 1080,
        QualityPreset.Q_720P: 720,
        QualityPreset.Q_480P: 480,
    }
    height = height_map.get(preset, 1080)
    return f"bv*[height<={height}]+ba/b[height<={height}]/bv*+ba/b"


def build_cookie_options(settings: AppSettings) -> dict[str, Any]:
    """Build yt-dlp cookie configuration without storing any password."""
    source = settings.cookie_source or BrowserCookieSource.NONE.value
    if source == BrowserCookieSource.NONE.value:
        return {}
    if source == BrowserCookieSource.COOKIES_FILE.value:
        cookie_path = (settings.cookies_file_path or "").strip()
        if cookie_path and Path(cookie_path).expanduser().is_file():
            return {"cookiefile": str(Path(cookie_path).expanduser())}
        logger.warning("Configured cookies.txt file not found: %s", cookie_path)
        return {}
    profile = (settings.cookie_profile or "").strip() or None
    return {"cookiesfrombrowser": (source, profile, None, None)}


def render_output_template(item: QueueItem, settings: AppSettings) -> str:
    """Render a Windows-safe output filename template preserving playlist order & length limits."""
    if item.playlist_id is not None:
        raw_template = settings.output_template.strip() or "%(playlist_index)03d - %(title)s.%(ext)s"

        def _replace_index(match: re.Match[str]) -> str:
            fmt = match.group(1)
            if fmt.endswith("d"):
                width_str = fmt[:-1]
                try:
                    return f"{int(item.playlist_index):{width_str}d}"
                except ValueError:
                    return f"{int(item.playlist_index):03d}"
            return str(item.playlist_index)

        tpl = _PLAYLIST_INDEX_TOKEN.sub(_replace_index, raw_template)
    else:
        tpl = settings.single_output_template.strip() or "%(title)s.%(ext)s"

    # Cap title length so Windows MAX_PATH never breaks .fXXX.mp4.part-Frag* temp files.
    tpl = tpl.replace("%(title)s", "%(title).120s")
    # Include video ID in default templates so identical titles never collide during merge/recovery.
    if "%(id)s" not in tpl and tpl.endswith(".%(ext)s"):
        tpl = tpl[:-len(".%(ext)s")] + " [%(id)s].%(ext)s"
    return tpl


def _supports_js_runtimes_option() -> bool:
    """Safely check whether the installed yt-dlp version supports js_runtimes."""
    try:
        import yt_dlp  # type: ignore

        ver = getattr(yt_dlp.version, "__version__", "2024.01.01")
        year = int(str(ver).split(".")[0])
        return year >= 2025
    except Exception:
        return False


def _archive_contains_video(archive_path: Path, video_id: str) -> bool:
    if not video_id or not archive_path.is_file():
        return False
    try:
        for raw in archive_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = raw.strip().split()
            if len(parts) >= 2 and parts[1] == video_id:
                return True
            if len(parts) == 1 and parts[0] == video_id:
                return True
    except OSError:
        return False
    return False


def _is_subtitle_error(message: str) -> bool:
    return bool(_SUBTITLE_ERROR_RE.search(message or ""))


def build_extract_options(
    settings: AppSettings,
    logger_obj: YtDlpLogCapture | None = None,
    single_video_only: bool = False,
) -> dict[str, Any]:
    """Construct yt-dlp options for fast, flat metadata extraction."""
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": False,
        "no_color": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "ignoreerrors": True,
        "noplaylist": single_video_only,
        "socket_timeout": settings.socket_timeout_seconds,
        "retries": 1,
        "extractor_retries": 1,
    }
    opts.update(build_cookie_options(settings))
    js = find_js_runtime()
    if js and _supports_js_runtimes_option():
        opts["js_runtimes"] = js
    if logger_obj is not None:
        opts["logger"] = logger_obj
    return opts


def build_download_options(
    item: QueueItem,
    settings: AppSettings,
    archive_path: Path,
    *,
    ffmpeg_info: FFmpegInfo | None = None,
    adaptive_mode: bool = False,
    defer_merge: bool = False,
    enable_subtitles: bool | None = None,
    progress_hook: Callable[[dict[str, Any]], None] | None = None,
    postprocessor_hook: Callable[[dict[str, Any]], None] | None = None,
    logger_obj: YtDlpLogCapture | None = None,
) -> dict[str, Any]:
    """Construct hardened yt-dlp options for downloading a single sequential item."""
    out_dir = Path(item.output_dir or settings.download_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    template = render_output_template(item, settings)

    is_mp3 = item.quality == QualityPreset.MP3.value
    use_subs = (
        (settings.embed_subtitles if enable_subtitles is None else enable_subtitles)
        and not is_mp3
        and ffmpeg_info is not None
    )

    opts: dict[str, Any] = {
        "format": build_format_selector(item.quality),
        "outtmpl": str(out_dir / template),
        "noplaylist": True,
        "ignoreerrors": False,
        "continuedl": True,
        "nopart": False,
        "overwrites": False,
        "windowsfilenames": True,
        "restrictfilenames": False,
        "quiet": True,
        "no_warnings": False,
        "no_color": True,
        "noprogress": True,
        # Strictly 1 HTTP request at a time for maximum YouTube traffic safety.
        "concurrent_fragment_downloads": 1,
        # Maximize single-stream throughput via fixed large RAM read/write buffer.
        "buffersize": max(1, int(settings.stream_buffer_mb)) * 1024 * 1024,
        "noresizebuffer": True,
        "socket_timeout": max(30, settings.socket_timeout_seconds),
        # Hardened retry counts for long videos so transient tail drops resume instead of dying at 99%.
        "retries": 6 if not adaptive_mode else 8,
        "fragment_retries": 10 if not adaptive_mode else 12,
        "extractor_retries": 4 if not adaptive_mode else 6,
        "file_access_retries": 5,
        "retry_sleep_functions": {
            "http": lambda n: min(30, 2 ** min(n, 5)),
            "fragment": lambda n: min(20, 2 ** min(n, 4)),
            "file_access": lambda n: min(10, n + 1),
        },
    }

    # Only delegate archive writing to yt-dlp when yt-dlp itself finishes merging.
    # In deferred single-pass mode, QueueManager records archive IDs ONLY after FFmpeg verification passes.
    if not defer_merge:
        opts["download_archive"] = str(archive_path)

    chunk_mb = max(0, int(settings.long_video_chunk_size_mb))
    if adaptive_mode and chunk_mb == 0:
        chunk_mb = 10
    if chunk_mb > 0:
        opts["http_chunk_size"] = chunk_mb * 1024 * 1024

    if ffmpeg_info is not None:
        opts["ffmpeg_location"] = ffmpeg_info.path

    if use_subs:
        opts["writesubtitles"] = True
        opts["writeautomaticsub"] = bool(settings.include_auto_subtitles)
        opts["subtitleslangs"] = settings.subtitle_lang_list()
        opts["subtitlesformat"] = "srt/vtt/best"
        opts["sleep_interval_subtitles"] = 3

    postprocessors: list[dict[str, Any]] = []
    if is_mp3:
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": str(settings.mp3_bitrate_kbps),
            }
        )
        if settings.embed_metadata and ffmpeg_info is not None:
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
        if settings.embed_thumbnail and ffmpeg_info is not None:
            opts["writethumbnail"] = True
            postprocessors.append({"key": "EmbedThumbnail"})
    else:
        opts["merge_output_format"] = settings.merge_output_format or "mp4"
        if not defer_merge:
            if use_subs:
                postprocessors.append({"key": "FFmpegSubtitlesConvertor", "format": "srt"})
                postprocessors.append({"key": "FFmpegEmbedSubtitle", "already_have_subtitle": settings.keep_subtitle_files})
            if settings.embed_metadata and ffmpeg_info is not None:
                postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})
            if settings.embed_thumbnail and ffmpeg_info is not None:
                opts["writethumbnail"] = True
                postprocessors.append({"key": "EmbedThumbnail"})

    if postprocessors:
        opts["postprocessors"] = postprocessors

    opts.update(build_cookie_options(settings))
    js = find_js_runtime()
    if js and _supports_js_runtimes_option():
        opts["js_runtimes"] = js
    if logger_obj is not None:
        opts["logger"] = logger_obj
    if progress_hook is not None:
        opts["progress_hooks"] = [progress_hook]
    if postprocessor_hook is not None:
        opts["postprocessor_hooks"] = [postprocessor_hook]
    return opts
