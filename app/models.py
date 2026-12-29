"""Data models and enumerations for YouTube Playlist Downloader."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class QualityPreset(str, Enum):
    """Supported download quality and format presets."""

    BEST = "best"
    Q_2160P = "2160p"
    Q_1440P = "1440p"
    Q_1080P = "1080p"
    Q_720P = "720p"
    Q_480P = "480p"
    MP3 = "mp3"

    @property
    def label(self) -> str:
        return QUALITY_LABELS[self]

    @property
    def is_audio_only(self) -> bool:
        return self is QualityPreset.MP3


QUALITY_LABELS: dict[QualityPreset, str] = {
    QualityPreset.BEST: "Best Available",
    QualityPreset.Q_2160P: "4K (2160p)",
    QualityPreset.Q_1440P: "2K (1440p)",
    QualityPreset.Q_1080P: "1080p",
    QualityPreset.Q_720P: "720p",
    QualityPreset.Q_480P: "480p",
    QualityPreset.MP3: "MP3 Audio",
}


class ItemStatus(str, Enum):
    """Lifecycle states of a queue item."""

    WAITING = "waiting"
    DOWNLOADING = "downloading"
    RETRYING = "retrying"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"

    @property
    def display(self) -> str:
        return {
            ItemStatus.WAITING: "Waiting",
            ItemStatus.DOWNLOADING: "Downloading",
            ItemStatus.RETRYING: "Retrying",
            ItemStatus.PAUSED: "Paused",
            ItemStatus.COMPLETED: "Completed",
            ItemStatus.FAILED: "Failed",
            ItemStatus.SKIPPED: "Skipped",
        }[self]


class ErrorCategory(str, Enum):
    """Traffic and extraction error categories."""

    NONE = "none"
    RATE_LIMIT_429 = "http_429"
    BOT_CHECK = "bot_check"
    FORBIDDEN_403 = "http_403"
    SERVER_503 = "http_503"
    THROTTLED = "throttled"
    UNAVAILABLE = "unavailable"
    NETWORK_TIMEOUT = "network_timeout"
    MISSING_FFMPEG = "missing_ffmpeg"
    DISK_SPACE = "disk_space"
    UNKNOWN = "unknown"

    @property
    def display(self) -> str:
        return {
            ErrorCategory.NONE: "OK",
            ErrorCategory.RATE_LIMIT_429: "HTTP 429 · Rate Limited",
            ErrorCategory.BOT_CHECK: "Bot Verification Required",
            ErrorCategory.FORBIDDEN_403: "HTTP 403 · Access Forbidden",
            ErrorCategory.SERVER_503: "HTTP 503 · Temporary Server Error",
            ErrorCategory.THROTTLED: "Download Throttling",
            ErrorCategory.UNAVAILABLE: "Video Unavailable",
            ErrorCategory.NETWORK_TIMEOUT: "Network / Timeout",
            ErrorCategory.MISSING_FFMPEG: "FFmpeg Missing",
            ErrorCategory.DISK_SPACE: "Low Disk Space",
            ErrorCategory.UNKNOWN: "Download Error",
        }[self]


class BrowserCookieSource(str, Enum):
    """Browser cookie sources supported by yt-dlp."""

    NONE = "none"
    CHROME = "chrome"
    EDGE = "edge"
    FIREFOX = "firefox"
    BRAVE = "brave"
    OPERA = "opera"
    VIVALDI = "vivaldi"
    CHROMIUM = "chromium"
    COOKIES_FILE = "cookies_file"

    @property
    def label(self) -> str:
        return {
            BrowserCookieSource.NONE: "Disabled",
            BrowserCookieSource.CHROME: "Google Chrome",
            BrowserCookieSource.EDGE: "Microsoft Edge",
            BrowserCookieSource.FIREFOX: "Mozilla Firefox",
            BrowserCookieSource.BRAVE: "Brave",
            BrowserCookieSource.OPERA: "Opera",
            BrowserCookieSource.VIVALDI: "Vivaldi",
            BrowserCookieSource.CHROMIUM: "Chromium",
            BrowserCookieSource.COOKIES_FILE: "cookies.txt file",
        }[self]


@dataclass
class AppSettings:
    """User-configurable application settings stored locally in SQLite."""

    download_dir: str = ""
    archive_file: str = ""
    quality: str = QualityPreset.Q_1080P.value
    output_template: str = "%(playlist_index)03d - %(title)s.%(ext)s"
    single_output_template: str = "%(title)s.%(ext)s"
    merge_output_format: str = "mp4"
    mp3_bitrate_kbps: int = 192
    embed_metadata: bool = True
    embed_thumbnail: bool = False

    # Subtitles (embedded directly inside the video container)
    embed_subtitles: bool = True
    subtitle_languages: str = "en"
    include_auto_subtitles: bool = True
    keep_subtitle_files: bool = False

    # Long-video robustness & single-request max throughput (no concurrent requests)
    long_video_chunk_size_mb: int = 10
    stream_buffer_mb: int = 16
    auto_repair_unmerged: bool = True
    fallback_to_mkv_on_merge_error: bool = True
    faststart_max_mb: int = 500
    merge_timeout_minutes: int = 30

    # Smart Traffic Protection
    strict_sequential: bool = True
    delay_min_seconds: int = 5
    delay_max_seconds: int = 10
    max_retries: int = 4
    base_retry_delay_seconds: int = 15
    rate_limit_pause_seconds: int = 180
    rate_limit_max_auto_resumes: int = 5
    auto_resume_on_429: bool = True
    adaptive_throttling: bool = True
    throttle_speed_threshold_bps: int = 128 * 1024
    throttle_duration_seconds: int = 20
    socket_timeout_seconds: int = 30
    use_playlist_subfolder: bool = True

    # Cookies (no password ever stored)
    cookie_source: str = BrowserCookieSource.NONE.value
    cookie_profile: str = ""
    cookies_file_path: str = ""

    # FFmpeg
    ffmpeg_path: str = ""

    # Automatic playlist updates
    auto_update_playlists: bool = False
    auto_update_interval_minutes: int = 60

    # Battery efficiency & silent Windows auto-resume
    auto_resume_on_startup: bool = True
    startup_delay_seconds: int = 15
    battery_saver_mode: bool = True
    progress_save_interval_seconds: int = 10

    def normalized(self) -> "AppSettings":
        """Clamp invalid numeric values into safe operating bounds."""
        self.delay_min_seconds = max(0, min(600, int(self.delay_min_seconds)))
        self.delay_max_seconds = max(self.delay_min_seconds, min(600, int(self.delay_max_seconds)))
        self.max_retries = max(0, min(15, int(self.max_retries)))
        self.base_retry_delay_seconds = max(5, min(600, int(self.base_retry_delay_seconds)))
        self.rate_limit_pause_seconds = max(15, min(3600, int(self.rate_limit_pause_seconds)))
        self.rate_limit_max_auto_resumes = max(0, min(20, int(self.rate_limit_max_auto_resumes)))
        self.throttle_speed_threshold_bps = max(16 * 1024, int(self.throttle_speed_threshold_bps))
        self.throttle_duration_seconds = max(5, min(300, int(self.throttle_duration_seconds)))
        self.socket_timeout_seconds = max(10, min(180, int(self.socket_timeout_seconds)))
        self.mp3_bitrate_kbps = max(64, min(320, int(self.mp3_bitrate_kbps)))
        self.auto_update_interval_minutes = max(5, min(1440, int(self.auto_update_interval_minutes)))
        self.long_video_chunk_size_mb = max(0, min(100, int(self.long_video_chunk_size_mb)))
        self.stream_buffer_mb = max(1, min(128, int(self.stream_buffer_mb)))
        self.faststart_max_mb = max(0, min(5000, int(self.faststart_max_mb)))
        self.merge_timeout_minutes = max(5, min(240, int(self.merge_timeout_minutes)))
        self.startup_delay_seconds = max(0, min(180, int(self.startup_delay_seconds)))
        self.progress_save_interval_seconds = max(2, min(60, int(self.progress_save_interval_seconds)))
        self.subtitle_languages = (self.subtitle_languages or "en").strip() or "en"
        if self.merge_output_format not in {"mp4", "mkv", "webm"}:
            self.merge_output_format = "mp4"
        if self.quality not in {q.value for q in QualityPreset}:
            self.quality = QualityPreset.Q_1080P.value
        if self.cookie_source not in {c.value for c in BrowserCookieSource}:
            self.cookie_source = BrowserCookieSource.NONE.value
        return self

    def subtitle_lang_list(self) -> list[str]:
        """Parse comma-separated subtitle language codes safely."""
        parts = [p.strip() for p in (self.subtitle_languages or "").replace(";", ",").split(",")]
        cleaned = [p for p in parts if p]
        return cleaned or ["en"]


@dataclass
class PlaylistRecord:
    """Tracked playlist stored in SQLite."""

    id: Optional[int]
    url: str
    title: str
    uploader: str = ""
    quality: str = QualityPreset.Q_1080P.value
    output_dir: str = ""
    thumbnail_url: str = ""
    video_count: int = 0
    completed_count: int = 0
    auto_update: bool = False
    last_checked_at: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class QueueItem:
    """Single downloadable video item inside the persistent sequential queue."""

    id: Optional[int]
    video_id: str
    url: str
    title: str
    playlist_id: Optional[int] = None
    playlist_title: str = ""
    uploader: str = ""
    playlist_index: int = 1
    duration_seconds: Optional[int] = None
    thumbnail_url: str = ""
    quality: str = QualityPreset.Q_1080P.value
    output_dir: str = ""
    status: str = ItemStatus.WAITING.value
    progress_percent: float = 0.0
    speed_bps: float = 0.0
    eta_seconds: Optional[int] = None
    downloaded_bytes: int = 0
    total_bytes: int = 0
    file_path: str = ""
    retry_count: int = 0
    max_retries: int = 4
    next_retry_at: Optional[float] = None
    error_category: str = ErrorCategory.NONE.value
    error_message: str = ""
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    completed_at: str = ""

    @property
    def status_enum(self) -> ItemStatus:
        try:
            return ItemStatus(self.status)
        except ValueError:
            return ItemStatus.WAITING

    @property
    def error_enum(self) -> ErrorCategory:
        try:
            return ErrorCategory(self.error_category)
        except ValueError:
            return ErrorCategory.UNKNOWN


@dataclass
class HistoryEntry:
    """Persistent download history row."""

    id: Optional[int]
    video_id: str
    title: str
    url: str
    quality: str
    status: str
    playlist_id: Optional[int] = None
    playlist_title: str = ""
    file_path: str = ""
    file_size_bytes: int = 0
    error_category: str = ErrorCategory.NONE.value
    error_message: str = ""
    downloaded_at: str = field(default_factory=utc_now_iso)


@dataclass
class TrafficEvent:
    """Structured event logged when traffic limits or retries occur."""

    id: Optional[int]
    timestamp: str
    level: str
    category: str
    message: str
    action_taken: str = ""
    video_id: str = ""


@dataclass
class ExtractedPlaylist:
    """Result of yt-dlp playlist/video metadata extraction."""

    url: str
    is_playlist: bool
    title: str
    uploader: str
    entries: list[QueueItem]
    thumbnail_url: str = ""
    total_duration_seconds: Optional[int] = None


@dataclass
class RecoveryState:
    """Current Smart Recovery banner state exposed to the UI."""

    active: bool = False
    category: str = ErrorCategory.NONE.value
    title: str = ""
    message: str = ""
    recommendation: str = ""
    pause_until: Optional[float] = None
    remaining_seconds: int = 0
    auto_resume_enabled: bool = True
    attempt: int = 0
    max_attempts: int = 5
    completed_count: int = 0
    remaining_count: int = 0
    total_count: int = 0
