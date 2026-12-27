"""yt-dlp download engine wrapper with single-pass FFmpeg merging & subtitle embedding."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from pathlib import Path
import re
import shutil
import threading
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

from app.config import get_app_dir
from app.media_recovery import (
    SubtitleTrack,
    check_disk_space,
    discover_unmerged_groups,
    merge_streams_with_ffmpeg,
    probe_media,
    repair_unmerged_group,
    subtitle_track_from_path,
)
from app.models import (
    AppSettings,
    BrowserCookieSource,
    ExtractedPlaylist,
    ItemStatus,
    QualityPreset,
    QueueItem,
)
from app.traffic import ThrottleDetector, format_duration

logger = logging.getLogger("yt_downloader.engine")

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
    eta_seconds: Optional[int] = None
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

    def __init__(self, on_message: Optional[Callable[[str, str], None]] = None) -> None:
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


def find_ffmpeg(custom_path: str = "") -> Optional[FFmpegInfo]:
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


def find_js_runtime() -> Optional[dict[str, dict[str, str]]]:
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
    logger_obj: Optional[YtDlpLogCapture] = None,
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
    ffmpeg_info: Optional[FFmpegInfo] = None,
    adaptive_mode: bool = False,
    defer_merge: bool = False,
    enable_subtitles: Optional[bool] = None,
    progress_hook: Optional[Callable[[dict[str, Any]], None]] = None,
    postprocessor_hook: Optional[Callable[[dict[str, Any]], None]] = None,
    logger_obj: Optional[YtDlpLogCapture] = None,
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


def _best_thumbnail_url(obj: dict[str, Any], video_id: str = "") -> str:
    """Pick a reasonable thumbnail URL (medium/high, never oversized) from yt-dlp info."""
    direct = str(obj.get("thumbnail") or "").strip()
    if direct.startswith("http"):
        return direct
    thumbs = obj.get("thumbnails") or []
    if isinstance(thumbs, list) and thumbs:
        # Prefer width around 320-640px for fast, crisp previews.
        scored = [
            t for t in thumbs if isinstance(t, dict) and str(t.get("url") or "").startswith("http")
        ]
        if scored:
            scored.sort(key=lambda t: abs(int(t.get("width") or 480) - 480))
            return str(scored[0]["url"])
    if video_id and len(video_id) >= 6:
        return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
    return ""


def _make_entry_url(entry: dict[str, Any]) -> str:
    raw_url = str(entry.get("url") or entry.get("webpage_url") or "").strip()
    if raw_url.startswith("http://") or raw_url.startswith("https://"):
        return raw_url
    vid = str(entry.get("id") or raw_url).strip()
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    return raw_url


def _make_deferred_ydl_class() -> type[Any]:
    """Create a YoutubeDL subclass that hands off downloaded streams & subs to our single-pass muxer."""
    import yt_dlp  # type: ignore

    class _DeferredMergeYDL(yt_dlp.YoutubeDL):
        def __init__(self, params: dict[str, Any]) -> None:
            super().__init__(params)
            self.captured_handoff: Optional[dict[str, Any]] = None

        def post_process(self, filename: str, info: dict[str, Any], files_to_move: Any = None) -> dict[str, Any]:
            self.captured_handoff = {
                "filename": filename,
                "files_to_merge": list(info.get("__files_to_merge") or []),
                "requested_subtitles": dict(info.get("requested_subtitles") or {}),
                "title": str(info.get("title") or ""),
                "ext": str(info.get("ext") or ""),
                "duration": info.get("duration"),
            }
            info["filepath"] = filename
            return info

    return _DeferredMergeYDL


def _default_ydl_factory(opts: dict[str, Any]) -> Any:
    import yt_dlp  # type: ignore

    return yt_dlp.YoutubeDL(opts)


def _deferred_ydl_factory(opts: dict[str, Any]) -> Any:
    cls = _make_deferred_ydl_class()
    return cls(opts)


def _extract_subtitle_tracks(requested_subtitles: dict[str, Any], stem: str) -> list[SubtitleTrack]:
    tracks: list[SubtitleTrack] = []
    for lang, sub_info in (requested_subtitles or {}).items():
        if not isinstance(sub_info, dict):
            continue
        fp = sub_info.get("filepath")
        if not fp:
            continue
        p = Path(fp)
        if not p.is_file() or p.stat().st_size == 0:
            continue
        if p.suffix.lower() not in {".srt", ".vtt", ".ass", ".ssa", ".ttml", ".lrc"}:
            continue
        inferred = subtitle_track_from_path(p, stem=stem)
        if lang and inferred.lang_code == "und":
            from app.media_recovery import normalize_iso639

            code, label = normalize_iso639(str(lang))
            inferred.lang_code = code
            inferred.title = str(sub_info.get("name") or label)
        elif sub_info.get("name"):
            inferred.title = str(sub_info.get("name"))
        tracks.append(inferred)
    return tracks


def _collect_existing_subtitle_tracks(out_dir: Path, stem: str) -> list[SubtitleTrack]:
    tracks: list[SubtitleTrack] = []
    if not out_dir.exists() or not stem:
        return tracks
    for entry in out_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.suffix.lower() in {".srt", ".vtt", ".ass", ".ssa"} and entry.name.startswith(stem + "."):
            tracks.append(subtitle_track_from_path(entry, stem=stem))
    return sorted(tracks, key=lambda t: t.path.name.lower())


def _split_video_and_audio(files: list[str], ffmpeg_path: str) -> tuple[Optional[Path], Optional[Path], list[Path]]:
    """Identify primary video stream, primary audio stream, and any extra files."""
    video_candidates: list[Path] = []
    audio_candidates: list[Path] = []
    for raw in files:
        p = Path(raw)
        if not p.is_file():
            continue
        pr = probe_media(ffmpeg_path, p)
        if pr.has_video:
            video_candidates.append(p)
        elif pr.has_audio:
            audio_candidates.append(p)
        else:
            ext = p.suffix.lower()
            if ext in {".m4a", ".opus", ".ogg", ".aac", ".weba"}:
                audio_candidates.append(p)
            else:
                video_candidates.append(p)

    video_candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    audio_candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    video_p = video_candidates[0] if video_candidates else None
    audio_p = audio_candidates[0] if audio_candidates else None
    extras = video_candidates[1:] + audio_candidates[1:]
    return video_p, audio_p, extras


class DownloadEngine:
    """High-level extraction and single-item robust download facade around yt-dlp + FFmpeg."""

    def __init__(self, ydl_factory: Optional[Callable[[dict[str, Any]], Any]] = None) -> None:
        self._custom_ydl_factory = ydl_factory

    def extract_url(
        self,
        url: str,
        settings: AppSettings,
        quality: Optional[str] = None,
        single_video_only: bool = False,
    ) -> ExtractedPlaylist:
        """Extract playlist entries (preserving exact order) or a single video."""
        cleaned_url = (url or "").strip()
        if not is_supported_url(cleaned_url):
            raise ValueError("Please enter a valid YouTube video or playlist URL.")

        chosen_quality = quality or settings.quality
        log_cap = YtDlpLogCapture()
        opts = build_extract_options(
            settings, logger_obj=log_cap, single_video_only=single_video_only
        )
        factory = self._custom_ydl_factory or _default_ydl_factory

        try:
            with factory(opts) as ydl:
                info = ydl.extract_info(cleaned_url, download=False)
        except Exception as exc:
            diag = log_cap.combined_diagnostics
            detail = f"{exc}\n{diag}".strip() if diag else str(exc)
            raise RuntimeError(detail) from exc

        if not info:
            diag = log_cap.combined_diagnostics or "Could not extract metadata from this URL."
            raise RuntimeError(diag)

        is_playlist = info.get("_type") in {"playlist", "multi_video"} or "entries" in info
        if is_playlist and not single_video_only:
            raw_entries = list(info.get("entries") or [])
            title = str(info.get("title") or "YouTube Playlist").strip()
            uploader = str(info.get("uploader") or info.get("channel") or "").strip()
            items: list[QueueItem] = []

            for idx, entry in enumerate(raw_entries, start=1):
                if not entry:
                    continue
                entry_url = _make_entry_url(entry)
                video_id = str(entry.get("id") or "").strip()
                if not video_id:
                    qs = parse_qs(urlparse(entry_url).query)
                    video_id = (qs.get("v") or [f"item_{idx}"])[0]
                entry_title = str(entry.get("title") or video_id).strip()
                duration = entry.get("duration")
                duration_int = int(duration) if isinstance(duration, (int, float)) and duration > 0 else None
                entry_uploader = str(entry.get("uploader") or entry.get("channel") or uploader).strip()

                lower_title = entry_title.lower()
                initial_status = ItemStatus.WAITING.value
                initial_error = ""
                if lower_title in {"[private video]", "[deleted video]"}:
                    initial_status = ItemStatus.SKIPPED.value
                    initial_error = "Video is private or deleted."

                items.append(
                    QueueItem(
                        id=None,
                        video_id=video_id,
                        url=entry_url,
                        title=entry_title,
                        playlist_title=title,
                        uploader=entry_uploader,
                        playlist_index=idx,
                        duration_seconds=duration_int,
                        thumbnail_url=_best_thumbnail_url(entry, video_id=video_id),
                        quality=chosen_quality,
                        status=initial_status,
                        max_retries=settings.max_retries,
                        error_message=initial_error,
                    )
                )

            pl_thumb = _best_thumbnail_url(info)
            if not pl_thumb and items:
                pl_thumb = next((it.thumbnail_url for it in items if it.thumbnail_url), "")
            total_dur = sum(it.duration_seconds for it in items if it.duration_seconds) or None

            return ExtractedPlaylist(
                url=str(info.get("webpage_url") or cleaned_url),
                is_playlist=True,
                title=title,
                uploader=uploader,
                entries=items,
                thumbnail_url=pl_thumb,
                total_duration_seconds=total_dur,
            )

        video_id = str(info.get("id") or "").strip()
        if not video_id:
            raise RuntimeError("Could not determine video ID from URL.")
        title = str(info.get("title") or video_id).strip()
        uploader = str(info.get("uploader") or info.get("channel") or "").strip()
        duration = info.get("duration")
        duration_int = int(duration) if isinstance(duration, (int, float)) and duration > 0 else None
        entry_url = str(info.get("webpage_url") or cleaned_url)
        vid_thumb = _best_thumbnail_url(info, video_id=video_id)
        item = QueueItem(
            id=None,
            video_id=video_id,
            url=entry_url,
            title=title,
            uploader=uploader,
            playlist_index=1,
            duration_seconds=duration_int,
            thumbnail_url=vid_thumb,
            quality=chosen_quality,
            status=ItemStatus.WAITING.value,
            max_retries=settings.max_retries,
        )
        return ExtractedPlaylist(
            url=entry_url,
            is_playlist=False,
            title=title,
            uploader=uploader,
            entries=[item],
            thumbnail_url=vid_thumb,
            total_duration_seconds=duration_int,
        )

    def _try_recover_existing_streams(
        self,
        item: QueueItem,
        out_dir: Path,
        settings: AppSettings,
        ffmpeg_info: FFmpegInfo,
        cancel_event: threading.Event,
        on_progress: Optional[Callable[[DownloadProgress], None]],
        on_log: Optional[Callable[[str, str], None]],
    ) -> Optional[DownloadResult]:
        groups = discover_unmerged_groups(
            out_dir,
            video_id_filter=item.video_id if item.video_id else None,
            ffmpeg_path=ffmpeg_info.path,
        )
        for group in groups:
            if not group.is_complete_pair:
                continue
            if on_log:
                on_log(
                    "info",
                    f"Recovered complete unmerged stream files on disk for '{group.stem}' — merging directly without re-downloading!",
                )

            def _merge_prog(pct: float, stage: str, cur_s: float, tot_s: float) -> None:
                if on_progress:
                    detail = (
                        f"{stage} · {int(round(pct))}% ({format_duration(cur_s)} / {format_duration(tot_s)})"
                        if tot_s > 0
                        else stage
                    )
                    on_progress(DownloadProgress(percent=pct, status="processing", stage=detail))

            mres = repair_unmerged_group(
                group,
                ffmpeg_path=ffmpeg_info.path,
                target_container=settings.merge_output_format or "mp4",
                fallback_to_mkv=settings.fallback_to_mkv_on_merge_error,
                faststart_max_mb=settings.faststart_max_mb,
                min_timeout_minutes=settings.merge_timeout_minutes,
                keep_subtitle_files=settings.keep_subtitle_files,
                cancel_event=cancel_event,
                on_progress=_merge_prog,
                on_log=on_log,
            )
            if mres.cancelled:
                return DownloadResult(success=False, cancelled=True, error_message=mres.error_message)
            if mres.success:
                notes: list[str] = ["Recovered unmerged local streams"]
                if mres.used_fallback_container:
                    notes.append(f"Saved as {mres.container.upper()} (MP4 mux incompatible)")
                if mres.subtitles_skipped_warning:
                    notes.append(mres.subtitles_skipped_warning)
                return DownloadResult(
                    success=True,
                    file_path=mres.output_path,
                    file_size_bytes=mres.file_size_bytes,
                    embedded_subtitle_count=mres.embedded_subtitle_count,
                    used_recovery=True,
                    warning_message=" · ".join(notes),
                )
        return None

    def download_item(
        self,
        item: QueueItem,
        settings: AppSettings,
        archive_path: Path,
        *,
        cancel_event: threading.Event,
        adaptive_mode: bool = False,
        on_progress: Optional[Callable[[DownloadProgress], None]] = None,
        on_log: Optional[Callable[[str, str], None]] = None,
    ) -> DownloadResult:
        """Download exactly one queue item robustly with single-pass FFmpeg merge & subtitle embedding."""
        ffmpeg_info = find_ffmpeg(settings.ffmpeg_path)
        is_mp3 = item.quality == QualityPreset.MP3.value
        if is_mp3 and ffmpeg_info is None:
            return DownloadResult(
                success=False,
                error_message="FFmpeg is not installed or configured (required for MP3 extraction).",
            )

        out_dir = Path(item.output_dir or settings.download_dir).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)

        # Pre-check archive before downloading anything.
        if _archive_contains_video(archive_path, item.video_id):
            return DownloadResult(success=True, skipped_archive=True)

        use_deferred_merge = (
            self._custom_ydl_factory is None
            and not is_mp3
            and ffmpeg_info is not None
        )

        # Pre-flight recovery: if complete .fXXX video+audio streams already sit on disk, merge directly!
        if (
            self._custom_ydl_factory is None
            and settings.auto_repair_unmerged
            and not is_mp3
            and ffmpeg_info is not None
        ):
            recovered = self._try_recover_existing_streams(
                item, out_dir, settings, ffmpeg_info, cancel_event, on_progress, on_log
            )
            if recovered is not None:
                return recovered

        def _run_attempt(enable_subs: bool) -> tuple[Optional[DownloadResult], Optional[dict[str, Any]], YtDlpLogCapture, str]:
            log_cap = YtDlpLogCapture(on_message=on_log)
            detector = ThrottleDetector(
                speed_threshold_bps=settings.throttle_speed_threshold_bps,
                sustained_seconds=settings.throttle_duration_seconds,
            )
            detector.reset()
            last_filepath = {"value": ""}
            disk_checked = {"done": False}
            stream_idx = {"count": 0}

            def progress_hook(data: dict[str, Any]) -> None:
                if cancel_event.is_set():
                    raise DownloadCancelled("Download paused or cancelled.")

                status = str(data.get("status") or "")
                filename = str(data.get("filename") or data.get("tmpfilename") or "")
                if filename:
                    last_filepath["value"] = filename

                if status == "downloading":
                    downloaded = int(data.get("downloaded_bytes") or 0)
                    total = int(data.get("total_bytes") or data.get("total_bytes_estimate") or 0)
                    percent = (downloaded / total * 100.0) if total > 0 else 0.0
                    speed = float(data.get("speed") or 0.0)
                    eta = data.get("eta")
                    eta_int = int(eta) if isinstance(eta, (int, float)) and eta >= 0 else None

                    # Check free disk space once when yt-dlp reports stream size.
                    if not disk_checked["done"] and total > 50 * 1024 * 1024:
                        disk_checked["done"] = True
                        ok_space, free_b, req_b = check_disk_space(out_dir, int(total * 1.15))
                        if not ok_space:
                            raise DiskSpaceError(
                                f"Not enough free disk space ({free_b / (1024**3):.2f} GB free, "
                                f"need ~{req_b / (1024**3):.2f} GB)."
                            )

                    # Never abort via ThrottleDetector near completion (prevents 99% stuck/aborted failures!).
                    remaining_bytes = max(0, total - downloaded) if total > 0 else 999_999_999
                    near_end = percent >= 90.0 or (total > 0 and remaining_bytes < 20 * 1024 * 1024)
                    if (
                        settings.adaptive_throttling
                        and not adaptive_mode
                        and not near_end
                        and detector.observe(speed)
                    ):
                        raise DownloadThrottled(
                            f"Download throttling detected ({speed / 1024:.0f} KB/s sustained)."
                        )

                    stage_label = (
                        "Downloading audio stream"
                        if stream_idx["count"] >= 1 and filename.lower().endswith((".m4a", ".webm", ".opus", ".ogg", ".part"))
                        else "Downloading video stream"
                    )
                    if on_progress:
                        on_progress(
                            DownloadProgress(
                                percent=percent,
                                speed_bps=speed,
                                eta_seconds=eta_int,
                                downloaded_bytes=downloaded,
                                total_bytes=total,
                                status="downloading",
                                filename=filename,
                                stage=stage_label,
                            )
                        )
                elif status == "finished":
                    stream_idx["count"] += 1
                    detector.reset()
                    if on_progress:
                        on_progress(
                            DownloadProgress(
                                percent=99.0,
                                speed_bps=0.0,
                                eta_seconds=0,
                                status="processing",
                                filename=filename,
                                stage="Preparing to merge streams",
                            )
                        )

            def postprocessor_hook(data: dict[str, Any]) -> None:
                if cancel_event.is_set():
                    raise DownloadCancelled("Download paused or cancelled.")
                pp_name = str(data.get("postprocessor") or "")
                pp_status = str(data.get("status") or "")
                info_dict = data.get("info_dict") or {}
                fp = str(info_dict.get("filepath") or info_dict.get("_filename") or "")
                if fp:
                    last_filepath["value"] = fp
                if on_progress and pp_status in {"started", "processing"}:
                    friendly = {
                        "Merger": "Merging video & audio…",
                        "FFmpegMerger": "Merging video & audio…",
                        "SubtitlesConvertor": "Converting subtitles…",
                        "EmbedSubtitle": "Embedding subtitles into video…",
                        "ExtractAudio": "Converting to MP3 audio…",
                        "Metadata": "Writing metadata tags…",
                    }.get(pp_name, f"Processing ({pp_name})…")
                    on_progress(DownloadProgress(percent=99.0, status="processing", filename=fp, stage=friendly))

            opts = build_download_options(
                item=item,
                settings=settings,
                archive_path=archive_path,
                ffmpeg_info=ffmpeg_info,
                adaptive_mode=adaptive_mode,
                defer_merge=use_deferred_merge,
                enable_subtitles=enable_subs,
                progress_hook=progress_hook,
                postprocessor_hook=postprocessor_hook,
                logger_obj=log_cap,
            )

            factory = self._custom_ydl_factory or (
                _deferred_ydl_factory if use_deferred_merge else _default_ydl_factory
            )

            handoff: Optional[dict[str, Any]] = None
            try:
                with factory(opts) as ydl:
                    info = ydl.extract_info(item.url, download=True)
                    handoff = getattr(ydl, "captured_handoff", None)
                    if isinstance(info, dict):
                        requested = info.get("requested_downloads") or []
                        if requested and isinstance(requested[0], dict):
                            fp = str(requested[0].get("filepath") or "")
                            if fp:
                                last_filepath["value"] = fp
                        if not last_filepath["value"]:
                            last_filepath["value"] = str(info.get("_filename") or "")
            except DownloadCancelled:
                return DownloadResult(success=False, cancelled=True, file_path=last_filepath["value"], warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
            except DownloadThrottled as exc:
                return DownloadResult(success=False, throttled=True, file_path=last_filepath["value"], error_message=str(exc), warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
            except DiskSpaceError as exc:
                return DownloadResult(success=False, file_path=last_filepath["value"], error_message=str(exc), warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
            except Exception as exc:
                diag = log_cap.combined_diagnostics
                msg = f"{exc}\n{diag}".strip() if diag else str(exc)
                if "already been recorded in the archive" in msg:
                    return DownloadResult(success=True, skipped_archive=True, file_path=last_filepath["value"], warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
                return DownloadResult(success=False, file_path=last_filepath["value"], error_message=msg, warnings=log_cap.warnings), None, log_cap, last_filepath["value"]

            return None, handoff, log_cap, last_filepath["value"]

        want_subs = bool(settings.embed_subtitles) and not is_mp3 and ffmpeg_info is not None
        early_res, handoff, log_cap, last_fp = _run_attempt(enable_subs=want_subs)
        sub_fallback_warning = ""

        # If yt-dlp failed on subtitles (e.g. HTTP 429/404 on auto-captions), retry immediately WITHOUT subtitles
        # reusing all already-downloaded .part/.fXXX video+audio files so the long video is never lost!
        if (
            early_res is not None
            and not early_res.success
            and not early_res.cancelled
            and not early_res.throttled
            and want_subs
            and _is_subtitle_error(early_res.error_message)
        ):
            if on_log:
                on_log(
                    "warning",
                    "Subtitle download failed — retrying video download without failing on captions (preserving downloaded progress).",
                )
            sub_fallback_warning = "Subtitles could not be downloaded; video and audio saved intact."
            early_res, handoff, log_cap, last_fp = _run_attempt(enable_subs=False)

        if early_res is not None:
            # Before giving up on a download failure, check if complete unmerged .fXXX streams already finished!
            if (
                not early_res.success
                and not early_res.cancelled
                and not early_res.throttled
                and ffmpeg_info is not None
                and not is_mp3
                and settings.auto_repair_unmerged
            ):
                recovered = self._try_recover_existing_streams(
                    item, out_dir, settings, ffmpeg_info, cancel_event, on_progress, on_log
                )
                if recovered is not None:
                    return recovered
            return early_res

        # Deferred single-pass FFmpeg merge + subtitle embedding + integrity verification!
        if use_deferred_merge and ffmpeg_info is not None and handoff is not None:
            target_filename = Path(handoff["filename"])
            output_stem_path = target_filename.with_suffix("")
            files_to_merge = list(handoff.get("files_to_merge") or [])
            sub_tracks = _extract_subtitle_tracks(handoff.get("requested_subtitles") or {}, output_stem_path.name)
            if not sub_tracks and want_subs:
                sub_tracks = _collect_existing_subtitle_tracks(output_stem_path.parent, output_stem_path.name)

            if files_to_merge:
                video_p, audio_p, extras = _split_video_and_audio(files_to_merge, ffmpeg_info.path)
            else:
                # Single progressive video file (no separate audio stream needed).
                video_p = target_filename if target_filename.is_file() else (Path(last_fp) if last_fp else None)
                audio_p = None
                extras = []
                # If no subtitles to embed and progressive file is valid, skip redundant remux!
                if video_p and video_p.is_file() and not sub_tracks:
                    pr = probe_media(ffmpeg_info.path, video_p)
                    if pr.readable:
                        return DownloadResult(
                            success=True,
                            file_path=str(video_p),
                            file_size_bytes=video_p.stat().st_size,
                            warning_message=sub_fallback_warning,
                            warnings=log_cap.warnings,
                        )

            if video_p is not None and video_p.is_file():
                def _merge_prog(pct: float, stage: str, cur_s: float, tot_s: float) -> None:
                    if on_progress:
                        detail = (
                            f"{stage} · {int(round(pct))}% ({format_duration(cur_s)} / {format_duration(tot_s)})"
                            if tot_s > 0
                            else stage
                        )
                        on_progress(DownloadProgress(percent=pct, status="processing", filename=str(target_filename), stage=detail))

                mres = merge_streams_with_ffmpeg(
                    ffmpeg_path=ffmpeg_info.path,
                    video_path=video_p,
                    audio_path=audio_p,
                    output_stem_path=output_stem_path,
                    target_container=settings.merge_output_format or "mp4",
                    subtitles=sub_tracks,
                    title_metadata=handoff.get("title") or item.title,
                    fallback_to_mkv=settings.fallback_to_mkv_on_merge_error,
                    faststart_max_mb=settings.faststart_max_mb,
                    min_timeout_minutes=settings.merge_timeout_minutes,
                    keep_subtitle_files=settings.keep_subtitle_files,
                    extra_cleanup_files=extras,
                    cancel_event=cancel_event,
                    on_progress=_merge_prog,
                    on_log=on_log,
                )
                if mres.cancelled:
                    return DownloadResult(success=False, cancelled=True, error_message=mres.error_message, warnings=log_cap.warnings)
                if mres.success:
                    notes = [n for n in (sub_fallback_warning, mres.subtitles_skipped_warning) if n]
                    if mres.used_fallback_container:
                        notes.append(f"Saved as {mres.container.upper()} (MP4 mux incompatible)")
                    return DownloadResult(
                        success=True,
                        file_path=mres.output_path,
                        file_size_bytes=mres.file_size_bytes,
                        embedded_subtitle_count=mres.embedded_subtitle_count,
                        warning_message=" · ".join(notes),
                        warnings=log_cap.warnings,
                    )
                return DownloadResult(
                    success=False,
                    file_path=str(video_p),
                    error_message=mres.error_message,
                    warnings=log_cap.warnings,
                )

        # Standard / MP3 / mocked factory completion path
        if any("already been recorded in the archive" in w for w in log_cap.warnings):
            return DownloadResult(success=True, skipped_archive=True, file_path=last_fp, warnings=log_cap.warnings)

        if log_cap.errors and not last_fp:
            return DownloadResult(success=False, error_message=log_cap.combined_diagnostics, warnings=log_cap.warnings)

        final_path = last_fp
        if final_path:
            p = Path(final_path)
            if not p.exists():
                desired_ext = ".mp3" if is_mp3 else f".{settings.merge_output_format}"
                candidate = p.with_suffix(desired_ext)
                if candidate.exists():
                    final_path = str(candidate)

        file_size = 0
        if final_path:
            try:
                fp = Path(final_path)
                if fp.exists():
                    file_size = fp.stat().st_size
            except OSError:
                file_size = 0

        return DownloadResult(
            success=True,
            file_path=final_path,
            file_size_bytes=file_size,
            warning_message=sub_fallback_warning,
            warnings=log_cap.warnings,
        )
