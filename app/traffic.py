"""Smart Traffic Protection: error classification, backoff, throttling & recovery."""

from __future__ import annotations

from dataclasses import dataclass
import random
import re
import time
from typing import Optional

from app.models import ErrorCategory, RecoveryState


@dataclass(frozen=True)
class ClassifiedError:
    """Structured diagnosis for a yt-dlp extraction or download error."""

    category: ErrorCategory
    summary: str
    recommendation: str
    retryable: bool
    pauses_queue: bool = False
    refresh_session: bool = False


_ERROR_RULES: list[tuple[re.Pattern[str], ClassifiedError]] = [
    (
        re.compile(r"(http\s*error\s*429|too\s*many\s*requests|\b429\b.*rate)", re.IGNORECASE),
        ClassifiedError(
            category=ErrorCategory.RATE_LIMIT_429,
            summary="HTTP 429 detected (Too Many Requests).",
            recommendation=(
                "Queue paused automatically to protect your IP/session. Wait for the "
                "recovery countdown or increase inter-video delays in Settings."
            ),
            retryable=True,
            pauses_queue=True,
            refresh_session=True,
        ),
    ),
    (
        re.compile(
            r"(sign\s*in\s*to\s*confirm\s*you'?re\s*not\s*a\s*bot|"
            r"confirm\s*you\s*are\s*not\s*a\s*bot|"
            r"please\s*sign\s*in.*cookies|"
            r"use\s*--cookies-from-browser|"
            r"captcha|"
            r"confirm\s*your\s*age)",
            re.IGNORECASE,
        ),
        ClassifiedError(
            category=ErrorCategory.BOT_CHECK,
            summary="YouTube requested bot/account verification.",
            recommendation=(
                "Open Settings → Browser Cookies and select your signed-in browser "
                "(Chrome/Edge/Firefox/Brave) or supply a cookies.txt file, then resume."
            ),
            retryable=False,
            pauses_queue=True,
            refresh_session=True,
        ),
    ),
    (
        re.compile(r"(http\s*error\s*403|\b403\s*:\s*forbidden|access\s*forbidden)", re.IGNORECASE),
        ClassifiedError(
            category=ErrorCategory.FORBIDDEN_403,
            summary="HTTP 403 detected (Access Forbidden).",
            recommendation=(
                "Refreshing yt-dlp extraction session and retrying with exponential backoff. "
                "If this persists, update yt-dlp or configure browser cookies."
            ),
            retryable=True,
            pauses_queue=False,
            refresh_session=True,
        ),
    ),
    (
        re.compile(
            r"(http\s*error\s*50[0234]|service\s*unavailable|bad\s*gateway|gateway\s*time-?out|"
            r"temporary\s*server\s*error|temporarily\s*unavailable)",
            re.IGNORECASE,
        ),
        ClassifiedError(
            category=ErrorCategory.SERVER_503,
            summary="Temporary YouTube/server error (HTTP 5xx).",
            recommendation="Retrying automatically with exponential backoff.",
            retryable=True,
            pauses_queue=False,
            refresh_session=False,
        ),
    ),
    (
        re.compile(
            r"(throttl|nsig\s*extraction|n\s*challenge\s*solving|speed\s*restricted|"
            r"adaptive\s*throttle)",
            re.IGNORECASE,
        ),
        ClassifiedError(
            category=ErrorCategory.THROTTLED,
            summary="Download throttling detected.",
            recommendation=(
                "Switching to adaptive chunked download mode and refreshing session "
                "before retrying."
            ),
            retryable=True,
            pauses_queue=False,
            refresh_session=True,
        ),
    ),
    (
        re.compile(r"(not\s+enough\s+free\s+disk\s+space|no\s+space\s+left\s+on\s+device|disk\s+full)", re.IGNORECASE),
        ClassifiedError(
            category=ErrorCategory.DISK_SPACE,
            summary="Not enough free disk space to complete or merge this video.",
            recommendation=(
                "Free up disk space (long videos need ~2× their size during merging). "
                "Any downloaded video/audio stream files were preserved safely."
            ),
            retryable=False,
            pauses_queue=True,
            refresh_session=False,
        ),
    ),
    (
        re.compile(r"(ffmpeg\s+is\s+not\s+installed|ffprobe.*not\s+found|ffmpeg.*not\s+found)", re.IGNORECASE),
        ClassifiedError(
            category=ErrorCategory.MISSING_FFMPEG,
            summary="FFmpeg was not found for merging audio/video or MP3 conversion.",
            recommendation=(
                "Install FFmpeg on PATH or choose ffmpeg.exe inside Settings → FFmpeg. "
                "Alternatively reinstall imageio-ffmpeg."
            ),
            retryable=False,
            pauses_queue=True,
            refresh_session=False,
        ),
    ),
    (
        re.compile(
            r"(video\s+unavailable|private\s+video|this\s+video\s+has\s+been\s+removed|"
            r"this\s+video\s+is\s+no\s+longer\s+available|account.*terminated|"
            r"copyright\s+claim|members-only|join\s+this\s+channel|"
            r"not\s+available\s+in\s+your\s+country|geo-?restricted|"
            r"premieres\s+in|this\s+live\s+event\s+will\s+begin|requested\s+format\s+is\s+not\s+available)",
            re.IGNORECASE,
        ),
        ClassifiedError(
            category=ErrorCategory.UNAVAILABLE,
            summary="Video is unavailable or restricted.",
            recommendation="Skipping this video and recording the error so the playlist continues.",
            retryable=False,
            pauses_queue=False,
            refresh_session=False,
        ),
    ),
    (
        re.compile(
            r"(timed\s*out|read\s*timeout|connection\s*reset|connection\s*aborted|"
            r"connection\s*error|incomplete\s*read|temporary\s*failure\s*in\s*name\s*resolution|"
            r"getaddrinfo\s*failed|urlopen\s*error|ssl:\s*unexpected_eof|network\s*is\s*unreachable)",
            re.IGNORECASE,
        ),
        ClassifiedError(
            category=ErrorCategory.NETWORK_TIMEOUT,
            summary="Network interruption or request timeout.",
            recommendation="Retrying automatically after a short backoff delay.",
            retryable=True,
            pauses_queue=False,
            refresh_session=False,
        ),
    ),
]


def classify_error(raw_message: str) -> ClassifiedError:
    """Classify a raw yt-dlp/network error string into a Smart Traffic category."""
    text = (raw_message or "").strip()
    for pattern, result in _ERROR_RULES:
        if pattern.search(text):
            return result
    return ClassifiedError(
        category=ErrorCategory.UNKNOWN,
        summary="Unexpected download or extraction error.",
        recommendation="Retrying up to the configured limit, then recording the error.",
        retryable=True,
        pauses_queue=False,
        refresh_session=False,
    )


class BackoffPolicy:
    """Computes jittered inter-video delays and exponential retry intervals."""

    def __init__(self, rng: Optional[random.Random] = None) -> None:
        self._rng = rng or random.Random()

    def inter_video_delay(self, min_seconds: int, max_seconds: int) -> float:
        lo = max(0.0, float(min_seconds))
        hi = max(lo, float(max_seconds))
        if hi == lo:
            return lo
        return round(self._rng.uniform(lo, hi), 2)

    def retry_delay(
        self,
        category: ErrorCategory,
        attempt: int,
        base_seconds: int = 15,
        max_seconds: int = 600,
    ) -> float:
        """Compute progressively longer backoff delay (attempt is 1-based)."""
        multiplier = {
            ErrorCategory.RATE_LIMIT_429: 2.0,
            ErrorCategory.FORBIDDEN_403: 1.5,
            ErrorCategory.THROTTLED: 1.25,
            ErrorCategory.SERVER_503: 1.0,
            ErrorCategory.NETWORK_TIMEOUT: 0.75,
        }.get(category, 1.0)
        exp = max(0, int(attempt) - 1)
        raw = float(base_seconds) * multiplier * (2 ** exp)
        jitter = raw * self._rng.uniform(0.85, 1.15)
        return round(max(1.0, min(float(max_seconds), jitter)), 2)

    def rate_limit_pause_duration(
        self,
        configured_seconds: int,
        consecutive_events: int,
        max_seconds: int = 1800,
    ) -> float:
        """Progressively lengthen HTTP 429 cooldown pauses."""
        scale = min(4.0, 1.0 + 0.5 * max(0, consecutive_events - 1))
        return round(min(float(max_seconds), max(15.0, float(configured_seconds) * scale)), 1)


class ThrottleDetector:
    """Detects sustained low-speed throttling during an active download."""

    def __init__(
        self,
        speed_threshold_bps: int = 128 * 1024,
        sustained_seconds: float = 20.0,
        warmup_seconds: float = 6.0,
    ) -> None:
        self.speed_threshold_bps = max(1024, int(speed_threshold_bps))
        self.sustained_seconds = max(3.0, float(sustained_seconds))
        self.warmup_seconds = max(0.0, float(warmup_seconds))
        self._started_at: Optional[float] = None
        self._low_since: Optional[float] = None
        self._triggered = False

    def reset(self, now: Optional[float] = None) -> None:
        self._started_at = now if now is not None else time.monotonic()
        self._low_since = None
        self._triggered = False

    def observe(self, speed_bps: Optional[float], now: Optional[float] = None) -> bool:
        """Record a speed sample; returns True once when throttling is detected."""
        if self._triggered:
            return False
        ts = now if now is not None else time.monotonic()
        if self._started_at is None:
            self._started_at = ts
        if (ts - self._started_at) < self.warmup_seconds:
            return False
        if speed_bps is None or speed_bps <= 0:
            return False

        if speed_bps < self.speed_threshold_bps:
            if self._low_since is None:
                self._low_since = ts
            elif (ts - self._low_since) >= self.sustained_seconds:
                self._triggered = True
                return True
        else:
            self._low_since = None
        return False


def build_recovery_state(
    *,
    classified: ClassifiedError,
    pause_until: Optional[float],
    auto_resume_enabled: bool,
    attempt: int,
    max_attempts: int,
    stats: dict[str, int],
    now_epoch: Optional[float] = None,
) -> RecoveryState:
    """Create a snapshot of Smart Recovery status for the desktop GUI."""
    now = now_epoch if now_epoch is not None else time.time()
    remaining_s = max(0, int(round((pause_until - now)))) if pause_until else 0
    return RecoveryState(
        active=True,
        category=classified.category.value,
        title=classified.category.display,
        message=classified.summary,
        recommendation=classified.recommendation,
        pause_until=pause_until,
        remaining_seconds=remaining_s,
        auto_resume_enabled=auto_resume_enabled,
        attempt=attempt,
        max_attempts=max_attempts,
        completed_count=stats.get("completed", 0),
        remaining_count=stats.get("remaining", 0),
        total_count=stats.get("total", 0),
    )


def format_duration(seconds: Optional[float]) -> str:
    """Format seconds as H:MM:SS or M:SS."""
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_speed(bps: Optional[float]) -> str:
    """Format transfer rate in KB/s or MB/s."""
    if not bps or bps <= 0:
        return ""
    if bps >= 1024 * 1024:
        return f"{bps / (1024 * 1024):.1f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.0f} KB/s"
    return f"{bps:.0f} B/s"


def format_bytes(num_bytes: int) -> str:
    if not num_bytes or num_bytes <= 0:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024 or unit == "TB":
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{int(num_bytes)} B"
        num_bytes /= 1024
    return f"{num_bytes:.1f} TB"
