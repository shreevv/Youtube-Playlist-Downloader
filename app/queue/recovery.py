"""Traffic protection, retry backoff & HTTP 429 Smart Recovery mixin."""

from __future__ import annotations

import logging
import time

from app.engine import DownloadResult
from app.models import ErrorCategory, ItemStatus, QueueItem, RecoveryState
from app.traffic import build_recovery_state, classify_error

logger = logging.getLogger("yt_downloader.queue")


class RecoveryPolicyMixin:
    """Encapsulates throttle, HTTP 429 cooldown, retry backoff & inter-video delays."""

    def _handle_throttled(self, item: QueueItem, message: str) -> None:
        assert item.id is not None
        self._adaptive_items.add(item.id)
        next_attempt = item.retry_count + 1
        if next_attempt <= item.max_retries:
            delay = self.backoff.retry_delay(
                ErrorCategory.THROTTLED,
                next_attempt,
                self.settings.base_retry_delay_seconds,
            )
            retry_at = time.time() + delay
            self.db.set_queue_item_status(
                item.id,
                ItemStatus.RETRYING,
                error_category=ErrorCategory.THROTTLED,
                error_message=f"{message} Retrying in adaptive chunked mode.",
                next_retry_at=retry_at,
                retry_count=next_attempt,
            )
            self.db.log_traffic_event(
                "warning",
                ErrorCategory.THROTTLED,
                message,
                action_taken=f"Switched to adaptive mode; retry #{next_attempt} in {delay:.0f}s",
                video_id=item.video_id,
            )
            self._emit_log(
                "warning",
                f"Throttling detected on '{item.title}'. Retrying with adaptive mode in {delay:.0f}s.",
            )
        else:
            self.db.mark_item_terminal_error(
                item,
                ItemStatus.FAILED,
                ErrorCategory.THROTTLED,
                message,
            )
            self.history_changed.emit()
        self.queue_changed.emit()
        self._sync_startup_entry()
        self._schedule_next_wake()

    def _handle_download_error(self, item: QueueItem, result: DownloadResult) -> None:
        assert item.id is not None
        raw = "\n".join(filter(None, [result.error_message, *result.warnings]))
        classified = classify_error(raw)
        stats = self.db.get_queue_stats()

        if classified.category is ErrorCategory.RATE_LIMIT_429:
            self._consecutive_429 += 1
            self.db.set_queue_item_status(
                item.id,
                ItemStatus.WAITING,
                error_category=ErrorCategory.RATE_LIMIT_429,
                error_message=classified.summary,
            )
            auto_ok = (
                self.settings.auto_resume_on_429
                and self._consecutive_429 <= self.settings.rate_limit_max_auto_resumes
            )
            pause_s = self.backoff.rate_limit_pause_duration(
                self.settings.rate_limit_pause_seconds,
                self._consecutive_429,
            )
            pause_until = (time.time() + pause_s) if auto_ok else None
            self._recovery_pause_until = pause_until
            self._user_paused = not auto_ok
            stats = self.db.get_queue_stats()
            self._recovery_state = build_recovery_state(
                classified=classified,
                pause_until=pause_until,
                auto_resume_enabled=auto_ok,
                attempt=self._consecutive_429,
                max_attempts=self.settings.rate_limit_max_auto_resumes,
                stats=stats,
            )
            action = (
                f"Queue auto-paused for {int(pause_s)}s (attempt {self._consecutive_429}/"
                f"{self.settings.rate_limit_max_auto_resumes})"
                if auto_ok
                else "Queue paused (auto-resume limit reached or disabled)"
            )
            self.db.log_traffic_event(
                "warning", classified.category, classified.summary, action_taken=action, video_id=item.video_id
            )
            self._emit_log("warning", f"{classified.summary} {action}.")
            self.recovery_changed.emit(self._recovery_state)
            self.queue_changed.emit()
            self._sync_startup_entry(stats)
            self._emit_status("Auto Recovery", classified.summary)
            if auto_ok:
                self._schedule_next_wake()
            elif not self._ui_visible:
                # Auto-resume exhausted in background — exit cleanly instead of draining battery.
                self.background_idle.emit()
            return

        if classified.pauses_queue:
            self.db.set_queue_item_status(
                item.id,
                ItemStatus.WAITING,
                error_category=classified.category,
                error_message=classified.summary,
            )
            self._user_paused = True
            self._recovery_pause_until = None
            stats = self.db.get_queue_stats()
            self._recovery_state = build_recovery_state(
                classified=classified,
                pause_until=None,
                auto_resume_enabled=False,
                attempt=0,
                max_attempts=0,
                stats=stats,
            )
            self.db.log_traffic_event(
                "error",
                classified.category,
                classified.summary,
                action_taken="Queue paused awaiting user configuration",
                video_id=item.video_id,
            )
            self._emit_log("error", f"{classified.summary} {classified.recommendation}")
            self.recovery_changed.emit(self._recovery_state)
            self.queue_changed.emit()
            self._sync_startup_entry(stats)
            self._emit_status("Action Needed", classified.summary)
            if not self._ui_visible:
                # Non-recoverable blocker (bot check/disk/ffmpeg) — exit cleanly until user opens app.
                self.background_idle.emit()
            return

        if not classified.retryable:
            # Unavailable / private / deleted / geo-blocked -> skip and continue playlist.
            self.db.mark_item_terminal_error(
                item, ItemStatus.SKIPPED, classified.category, raw[:500] or classified.summary
            )
            self.db.log_traffic_event(
                "warning",
                classified.category,
                f"Skipped '{item.title}': {classified.summary}",
                action_taken="Recorded error and continued queue",
                video_id=item.video_id,
            )
            self._emit_log("warning", f"Skipped #{item.playlist_index:03d} ({item.title}): {classified.summary}")
            self.history_changed.emit()
            self.queue_changed.emit()
            self._sync_startup_entry()
            self._schedule_inter_video_delay(min_override=1, max_override=3)
            self._tick()
            return

        # Retryable error (403, 503, throttled, network timeout, unknown).
        next_attempt = item.retry_count + 1
        if next_attempt <= item.max_retries:
            if classified.refresh_session:
                self._adaptive_items.add(item.id)
            delay = self.backoff.retry_delay(
                classified.category,
                next_attempt,
                self.settings.base_retry_delay_seconds,
            )
            retry_at = time.time() + delay
            self.db.set_queue_item_status(
                item.id,
                ItemStatus.RETRYING,
                error_category=classified.category,
                error_message=f"{classified.summary} (retry {next_attempt}/{item.max_retries} in {int(delay)}s)",
                next_retry_at=retry_at,
                retry_count=next_attempt,
            )
            self.db.log_traffic_event(
                "warning",
                classified.category,
                f"{classified.summary} on '{item.title}'",
                action_taken=f"Scheduled retry {next_attempt}/{item.max_retries} in {int(delay)}s",
                video_id=item.video_id,
            )
            self._emit_log(
                "warning",
                f"{classified.summary} on '{item.title}'. Retry {next_attempt}/{item.max_retries} in {int(delay)}s.",
            )
        else:
            self.db.mark_item_terminal_error(
                item,
                ItemStatus.FAILED,
                classified.category,
                raw[:500] or classified.summary,
            )
            self.db.log_traffic_event(
                "error",
                classified.category,
                f"Failed after {item.max_retries} retries: '{item.title}'",
                action_taken="Marked Failed and continued queue",
                video_id=item.video_id,
            )
            self._emit_log("error", f"Failed #{item.playlist_index:03d} ({item.title}): {classified.summary}")
            self.history_changed.emit()

        self.queue_changed.emit()
        self._sync_startup_entry()
        self._schedule_inter_video_delay(min_override=2, max_override=5)
        self._tick()

    def _schedule_inter_video_delay(
        self, min_override: int | None = None, max_override: int | None = None
    ) -> None:
        if self._user_paused:
            return
        if self.db.get_next_pending_item() is None:
            self._next_start_at = None
            return
        lo = self.settings.delay_min_seconds if min_override is None else min_override
        hi = self.settings.delay_max_seconds if max_override is None else max_override
        delay = self.backoff.inter_video_delay(lo, hi)
        if delay > 0:
            self._next_start_at = time.time() + delay
            self._emit_log("info", f"Waiting {delay:.1f}s before next video (Smart Traffic Protection).")
            self._schedule_next_wake()
        else:
            self._next_start_at = None

    def _clear_recovery(self, reason: str) -> None:
        self._recovery_pause_until = None
        self._recovery_state = RecoveryState(active=False)
        self.recovery_changed.emit(self._recovery_state)
        self._emit_log("info", reason)
