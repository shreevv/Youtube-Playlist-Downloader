"""Unit tests for Smart Traffic Protection error classification, backoff & throttling."""

from __future__ import annotations

import random

from app.models import ErrorCategory
from app.traffic import BackoffPolicy, ThrottleDetector, classify_error, format_duration, format_speed


def test_error_classifications() -> None:
    assert classify_error("ERROR: HTTP Error 429: Too Many Requests").category is ErrorCategory.RATE_LIMIT_429
    assert classify_error("ERROR: HTTP Error 429: Too Many Requests").pauses_queue is True

    bot = classify_error("ERROR: Sign in to confirm you're not a bot. Use --cookies-from-browser")
    assert bot.category is ErrorCategory.BOT_CHECK
    assert bot.pauses_queue is True
    assert bot.retryable is False

    err_403 = classify_error("ERROR: unable to download video data: HTTP Error 403: Forbidden")
    assert err_403.category is ErrorCategory.FORBIDDEN_403
    assert err_403.retryable is True
    assert err_403.refresh_session is True

    err_503 = classify_error("HTTP Error 503: Service Unavailable")
    assert err_503.category is ErrorCategory.SERVER_503
    assert err_503.retryable is True

    err_thr = classify_error("nsig extraction failed; download throttled")
    assert err_thr.category is ErrorCategory.THROTTLED
    assert err_thr.refresh_session is True

    err_unavail = classify_error("ERROR: [youtube] abc: Video unavailable. This video has been removed")
    assert err_unavail.category is ErrorCategory.UNAVAILABLE
    assert err_unavail.retryable is False

    err_ff = classify_error("ERROR: Postprocessing: ffprobe and ffmpeg not found")
    assert err_ff.category is ErrorCategory.MISSING_FFMPEG
    assert err_ff.pauses_queue is True

    err_disk = classify_error("Not enough free disk space to merge safely")
    assert err_disk.category is ErrorCategory.DISK_SPACE
    assert err_disk.pauses_queue is True
    assert err_disk.retryable is False

    err_net = classify_error("urlopen error timed out")
    assert err_net.category is ErrorCategory.NETWORK_TIMEOUT
    assert err_net.retryable is True


def test_backoff_policy_grows_progressively() -> None:
    policy = BackoffPolicy(rng=random.Random(42))
    delay = policy.inter_video_delay(5, 10)
    assert 5.0 <= delay <= 10.0

    r1 = policy.retry_delay(ErrorCategory.SERVER_503, attempt=1, base_seconds=15)
    r2 = policy.retry_delay(ErrorCategory.SERVER_503, attempt=2, base_seconds=15)
    r3 = policy.retry_delay(ErrorCategory.SERVER_503, attempt=3, base_seconds=15)
    assert r1 < r2 < r3

    p1 = policy.rate_limit_pause_duration(180, consecutive_events=1)
    p2 = policy.rate_limit_pause_duration(180, consecutive_events=2)
    p3 = policy.rate_limit_pause_duration(180, consecutive_events=3)
    assert p1 == 180.0
    assert p2 == 270.0
    assert p3 == 360.0


def test_throttle_detector_ignores_warmup_and_fires_once() -> None:
    det = ThrottleDetector(speed_threshold_bps=100_000, sustained_seconds=10.0, warmup_seconds=5.0)
    det.reset(now=0.0)

    # During warmup -> never triggers
    assert det.observe(10_000, now=3.0) is False
    # After warmup, brief slow -> not yet
    assert det.observe(10_000, now=6.0) is False
    assert det.observe(20_000, now=12.0) is False
    # Sustained slow >= 10s -> triggers once
    assert det.observe(15_000, now=16.5) is True
    # Subsequent samples do not re-trigger
    assert det.observe(15_000, now=30.0) is False


def test_formatters() -> None:
    assert format_duration(65) == "01:05"
    assert format_duration(3661) == "1:01:01"
    assert format_speed(2 * 1024 * 1024) == "2.0 MB/s"
    assert format_speed(512 * 1024) == "512 KB/s"
