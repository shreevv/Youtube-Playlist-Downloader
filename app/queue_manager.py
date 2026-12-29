"""Sequential playlist queue coordinator with Smart Traffic Recovery."""

from __future__ import annotations

import logging
from pathlib import Path
import threading
import time
from typing import Optional

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from app.config import resolve_archive_path, resolve_download_dir, sanitize_folder_name
from app.database import Database
from app.downloader import DownloadEngine, DownloadProgress, DownloadResult
from app.models import (
    AppSettings,
    ErrorCategory,
    ExtractedPlaylist,
    ItemStatus,
    QueueItem,
    RecoveryState,
)
from app.traffic import (
    BackoffPolicy,
    build_recovery_state,
    classify_error,
    format_duration,
)
from app.power_startup import is_on_battery, sync_startup_registration

logger = logging.getLogger("yt_downloader.queue")


class _ExtractWorker(QThread):
    finished_ok = Signal(object, bool, object, bool)  # ExtractedPlaylist, is_update, playlist_id, preview_only
    failed = Signal(str, str, bool)  # url, error_msg, is_update

    def __init__(
        self,
        engine: DownloadEngine,
        url: str,
        settings: AppSettings,
        quality: str,
        single_video_only: bool = False,
        is_update: bool = False,
        playlist_id: Optional[int] = None,
        preview_only: bool = False,
    ) -> None:
        super().__init__()
        self._engine = engine
        self._url = url
        self._settings = settings
        self._quality = quality
        self._single_video_only = single_video_only
        self._is_update = is_update
        self._playlist_id = playlist_id
        self._preview_only = preview_only

    def run(self) -> None:
        try:
            extracted = self._engine.extract_url(
                url=self._url,
                settings=self._settings,
                quality=self._quality,
                single_video_only=self._single_video_only,
            )
            self.finished_ok.emit(extracted, self._is_update, self._playlist_id, self._preview_only)
        except Exception as exc:
            self.failed.emit(self._url, str(exc), self._is_update)


class _DownloadWorker(QThread):
    progress = Signal(int, object)  # item_id, DownloadProgress
    log_line = Signal(str, str)  # level, message
    completed = Signal(int, object)  # item_id, DownloadResult

    def __init__(
        self,
        engine: DownloadEngine,
        item: QueueItem,
        settings: AppSettings,
        archive_path: Path,
        adaptive_mode: bool = False,
    ) -> None:
        super().__init__()
        self._engine = engine
        self._item = item
        self._settings = settings
        self._archive_path = archive_path
        self._adaptive_mode = adaptive_mode
        self.cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        assert self._item.id is not None
        result = self._engine.download_item(
            item=self._item,
            settings=self._settings,
            archive_path=self._archive_path,
            cancel_event=self.cancel_event,
            adaptive_mode=self._adaptive_mode,
            on_progress=lambda p: self.progress.emit(self._item.id, p),
            on_log=lambda lvl, msg: self.log_line.emit(lvl, msg),
        )
        self.completed.emit(self._item.id, result)


class QueueManager(QObject):
    """Coordinates strict one-by-one downloads, delays, retries, and auto-recovery."""

    queue_changed = Signal()
    item_progress = Signal(int, float, float, object)  # id, pct, speed_bps, eta_s
    item_stage = Signal(int, float, float, object, str)  # id, pct, speed_bps, eta_s, stage_text
    status_changed = Signal(str, str)  # badge_label, detail_message
    recovery_changed = Signal(object)  # RecoveryState
    log_emitted = Signal(str, str)  # level, message
    extraction_busy = Signal(bool, str)
    playlist_analyzed = Signal(object)  # ExtractedPlaylist
    analysis_failed = Signal(str, str)  # url, message
    notification = Signal(str, str)  # level, message
    history_changed = Signal()
    playlists_changed = Signal()
    background_idle = Signal()  # emitted in background mode when no work can proceed

    def __init__(
        self,
        db: Database,
        engine: Optional[DownloadEngine] = None,
        backoff: Optional[BackoffPolicy] = None,
        auto_resume_on_boot: bool = False,
        manage_startup: bool = False,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.engine = engine or DownloadEngine()
        self.backoff = backoff or BackoffPolicy()
        self.settings: AppSettings = self.db.load_settings()
        self._auto_resume_on_boot = auto_resume_on_boot
        self._manage_startup = manage_startup
        self._ui_visible = not auto_resume_on_boot

        # Crash/restart recovery: return in-flight items to Waiting and sync archive.
        recovered = self.db.reset_interrupted_downloads()
        resumed_paused = 0
        requeued_failed = 0
        if auto_resume_on_boot:
            # On silent Windows restart, also automatically resume paused or errored playlists.
            resumed_paused = self.db.resume_paused_items()
            requeued_failed = self.db.requeue_failed_items(include_skipped=False)

        archive_path = resolve_archive_path(self.settings)
        self.db.sync_archive_file(archive_path)
        if recovered or resumed_paused or requeued_failed:
            self._emit_log(
                "info",
                f"Startup recovery: {recovered} interrupted, {resumed_paused} paused, "
                f"{requeued_failed} failed item(s) prepared to resume.",
            )

        self._user_paused = False
        self._shutdown = False
        self._active_worker: Optional[_DownloadWorker] = None
        self._active_item: Optional[QueueItem] = None
        self._extract_workers: list[_ExtractWorker] = []
        self._adaptive_items: set[int] = set()

        self._next_start_at: Optional[float] = None
        self._recovery_pause_until: Optional[float] = None
        self._recovery_state = RecoveryState(active=False)
        self._consecutive_429 = 0
        self._last_progress_persist: dict[int, float] = {}
        self._last_ui_progress_emit: dict[int, float] = {}
        self._update_check_queue: list[int] = []
        self._checking_updates = False

        # Ultra-battery-efficient single-shot wake timer (ZERO idle wakeups!).
        self._tick_timer = QTimer(self)
        self._tick_timer.setSingleShot(True)
        self._tick_timer.timeout.connect(self._tick)

        # Automatic playlist updates timer (disabled in silent background mode).
        self._auto_update_timer = QTimer(self)
        self._auto_update_timer.timeout.connect(self.check_playlist_updates)
        self._configure_auto_update_timer()

        stats = self.db.get_queue_stats()
        self.has_boot_work = stats["remaining"] > 0
        if auto_resume_on_boot:
            # Stay paused only until main.py's single-shot network-settle delay invokes start_background_resume().
            self._user_paused = True
        elif stats["remaining"] > 0:
            self._user_paused = True
            self._emit_status(
                "Paused",
                f"Previous queue restored · {stats['completed']} completed, {stats['remaining']} remaining. Click Resume to continue.",
            )
        else:
            self._emit_status("Ready", "Paste a YouTube video or playlist URL to begin.")

        self._sync_startup_entry(stats)

    # ---- Public control API ---------------------------------------------

    @property
    def is_paused(self) -> bool:
        return self._user_paused

    @property
    def is_downloading(self) -> bool:
        return self._active_worker is not None and self._active_worker.isRunning()

    @property
    def recovery_state(self) -> RecoveryState:
        return self._recovery_state

    def set_ui_visible(self, visible: bool) -> None:
        """Gate UI repaints and 1-second countdown ticks when hidden or minimized."""
        changed = self._ui_visible != visible
        self._ui_visible = visible
        if changed:
            self._schedule_next_wake()

    def start_background_resume(self) -> None:
        """Execute Resume automatically after Windows login network settle delay."""
        if self._shutdown:
            return
        stats = self.db.get_queue_stats()
        if stats["remaining"] <= 0:
            self._sync_startup_entry(stats)
            self.background_idle.emit()
            return
        self._emit_log("info", "Auto-resuming unfinished queue silently in background.")
        self.resume()

    def _sync_startup_entry(self, stats: Optional[dict[str, int]] = None) -> None:
        if not self._manage_startup:
            return
        sync_startup_registration(self.settings, stats if stats is not None else self.db.get_queue_stats())

    def update_settings(self, new_settings: AppSettings) -> None:
        self.settings = new_settings.normalized()
        self.db.save_settings(self.settings)
        self.db.sync_archive_file(resolve_archive_path(self.settings))
        self._configure_auto_update_timer()
        self._sync_startup_entry()
        self._emit_log("info", "Settings saved.")
        self.notification.emit("info", "Settings saved.")

    def analyze_url(self, url: str, quality: Optional[str] = None, single_video_only: bool = False) -> None:
        """Inspect URL metadata & populate Playlist Analysis screen without starting download."""
        self._start_extraction(url, quality=quality, single_video_only=single_video_only, preview_only=True)

    def add_url(self, url: str, quality: Optional[str] = None, single_video_only: bool = False) -> None:
        """Extract URL and immediately enqueue all videos sequentially."""
        self._start_extraction(url, quality=quality, single_video_only=single_video_only, preview_only=False)

    def _start_extraction(
        self,
        url: str,
        quality: Optional[str] = None,
        single_video_only: bool = False,
        preview_only: bool = False,
    ) -> None:
        cleaned = (url or "").strip()
        if not cleaned:
            self.notification.emit("warning", "Please paste a YouTube video or playlist URL.")
            return

        chosen_quality = quality or self.settings.quality
        self._emit_log("info", f"Analyzing URL: {cleaned}")
        self.extraction_busy.emit(True, "Fetching playlist metadata...")
        self._emit_status("Fetching", "Extracting video/playlist information...")

        worker = _ExtractWorker(
            engine=self.engine,
            url=cleaned,
            settings=self.settings,
            quality=chosen_quality,
            single_video_only=single_video_only,
            is_update=False,
            preview_only=preview_only,
        )
        worker.finished_ok.connect(self._on_extract_ok)
        worker.failed.connect(self._on_extract_failed)
        worker.finished.connect(lambda w=worker: self._cleanup_extract_worker(w))
        self._extract_workers.append(worker)
        worker.start()

    def enqueue_selected(
        self,
        extracted: ExtractedPlaylist,
        selected_indices: Optional[list[int]] = None,
        quality: Optional[str] = None,
        start_immediately: bool = True,
    ) -> tuple[int, int]:
        """Queue selected entries from an analyzed playlist preserving exact original order."""
        chosen_quality = quality or self.settings.quality
        archive_ids = self.db.sync_archive_file(resolve_archive_path(self.settings))
        base_dir = resolve_download_dir(self.settings)

        if selected_indices is not None:
            wanted = set(selected_indices)
            chosen_entries = [e for e in extracted.entries if e.playlist_index in wanted]
        else:
            chosen_entries = list(extracted.entries)

        if not chosen_entries:
            self.notification.emit("warning", "Select at least one video to queue.")
            return 0, 0

        if extracted.is_playlist:
            out_dir = (
                base_dir / sanitize_folder_name(extracted.title)
                if self.settings.use_playlist_subfolder
                else base_dir
            )
            out_dir.mkdir(parents=True, exist_ok=True)
            playlist = self.db.upsert_playlist(
                url=extracted.url,
                title=extracted.title,
                uploader=extracted.uploader,
                quality=chosen_quality,
                output_dir=str(out_dir),
                thumbnail_url=extracted.thumbnail_url,
                video_count=len(extracted.entries),
            )
            for item in chosen_entries:
                item.playlist_id = playlist.id
                item.playlist_title = playlist.title
                item.output_dir = str(out_dir)
                item.quality = chosen_quality
                item.max_retries = self.settings.max_retries
            self.playlists_changed.emit()
        else:
            for item in chosen_entries:
                item.output_dir = str(base_dir)
                item.quality = chosen_quality
                item.max_retries = self.settings.max_retries

        added, skipped = self.db.add_queue_items(chosen_entries, skip_archived_ids=archive_ids)
        if added > 0:
            self._emit_log(
                "info",
                f"Queued {added} selected video(s) from '{extracted.title}'"
                + (f" ({skipped} skipped/already completed)." if skipped else "."),
            )
            self.notification.emit(
                "info",
                f"Added {added} video(s) to queue"
                + (f" ({skipped} already completed)." if skipped else "."),
            )
            if start_immediately:
                self._user_paused = False
            self.queue_changed.emit()
            self._sync_startup_entry()
            if start_immediately:
                self._tick()
        else:
            msg = f"No new videos to add from '{extracted.title}' ({skipped} already completed or queued)."
            self._emit_log("info", msg)
            self.notification.emit("info", msg)
            self.queue_changed.emit()
            self._emit_status("Ready", msg)
        return added, skipped

    def pause(self) -> None:
        self._user_paused = True
        self._next_start_at = None
        self._tick_timer.stop()
        if self._active_worker is not None:
            self._emit_log("info", "Pausing current download gracefully...")
            self._active_worker.request_cancel()
        else:
            self.db.pause_all_active()
            self._emit_status("Paused", "Queue paused. Progress and order preserved.")
            self.queue_changed.emit()
        self._sync_startup_entry()

    def resume(self) -> None:
        """Resume sequential queue (also clears an active Smart Recovery wait)."""
        self._user_paused = False
        self._next_start_at = None
        if self._recovery_state.active:
            self._clear_recovery("Resumed by user.")
        resumed = self.db.resume_paused_items()
        if resumed:
            self._emit_log("info", f"Resumed {resumed} paused item(s).")
        self.queue_changed.emit()
        self._emit_status("Resuming", "Checking next unfinished video...")
        self._tick()

    def retry_failed(self, item_ids: Optional[list[int]] = None, include_skipped: bool = False) -> int:
        count = self.db.requeue_failed_items(item_ids=item_ids, include_skipped=include_skipped)
        if count > 0:
            self._emit_log("info", f"Re-queued {count} failed item(s) for retry.")
            self.notification.emit("info", f"Re-queued {count} item(s) for retry.")
            self._user_paused = False
            if self._recovery_state.active:
                self._clear_recovery("Retrying failed items.")
            self.queue_changed.emit()
            self._tick()
        else:
            self.notification.emit("info", "No failed items to retry.")
        return count

    def retry_single_item(self, item_id: int) -> None:
        self.retry_failed(item_ids=[item_id], include_skipped=True)

    def remove_item(self, item_id: int) -> None:
        if self._active_item and self._active_item.id == item_id and self._active_worker:
            self._active_worker.request_cancel()
        self.db.remove_queue_item(item_id)
        self.queue_changed.emit()
        self._sync_startup_entry()

    def clear_completed(self) -> int:
        removed = self.db.clear_completed_items()
        if removed:
            self._emit_log("info", f"Cleared {removed} completed item(s) from view (kept in SQLite history & archive).")
            self.queue_changed.emit()
            self._sync_startup_entry()
        return removed

    def check_playlist_updates(self, playlist_ids: Optional[list[int]] = None) -> None:
        if self._checking_updates:
            return
        if playlist_ids is not None:
            self._update_check_queue = list(playlist_ids)
        else:
            playlists = self.db.list_playlists(auto_update_only=True)
            self._update_check_queue = [p.id for p in playlists if p.id is not None]

        if not self._update_check_queue:
            if playlist_ids is not None:
                self.notification.emit("info", "No playlists selected to update.")
            return

        self._checking_updates = True
        self._emit_log("info", f"Checking {len(self._update_check_queue)} playlist(s) for new videos...")
        self._check_next_playlist_update()

    def shutdown(self) -> None:
        """Stop timers and active workers cleanly before app exits."""
        self._shutdown = True
        self._tick_timer.stop()
        self._auto_update_timer.stop()
        if self._active_worker is not None:
            self._active_worker.request_cancel()
            self._active_worker.wait(4000)
            if self._active_item and self._active_item.id is not None:
                self.db.set_queue_item_status(self._active_item.id, ItemStatus.WAITING)
        for worker in list(self._extract_workers):
            worker.wait(1500)
        self._sync_startup_entry()

    # ---- Adaptive event-driven timer (0 idle wakeups) -------------------

    def _configure_auto_update_timer(self) -> None:
        self._auto_update_timer.stop()
        # Never keep a periodic update timer alive in silent background resume mode.
        if self.settings.auto_update_playlists and not self._auto_resume_on_boot:
            interval_ms = max(5, self.settings.auto_update_interval_minutes) * 60 * 1000
            self._auto_update_timer.setInterval(interval_ms)
            self._auto_update_timer.start()

    def _arm_wake_until(self, deadline_epoch: float) -> None:
        if self._shutdown:
            return
        remaining_ms = max(50, int((deadline_epoch - time.time()) * 1000))
        # When UI is visible, tick once per second for live countdown labels.
        # When hidden / running silently in background, sleep straight to the exact deadline (1 wakeup!).
        wait_ms = min(1000, remaining_ms) if self._ui_visible else remaining_ms
        self._tick_timer.start(wait_ms)

    def _schedule_next_wake(self) -> None:
        self._tick_timer.stop()
        if self._shutdown or self.is_downloading:
            return
        now = time.time()
        if self._recovery_state.active and self._recovery_pause_until is not None:
            if self._recovery_state.auto_resume_enabled:
                self._arm_wake_until(self._recovery_pause_until)
            return
        if self._user_paused:
            return
        if self._next_start_at is not None and self._next_start_at > now:
            self._arm_wake_until(self._next_start_at)
            return
        soonest_retry = self.db.get_soonest_retry_at()
        if soonest_retry is not None:
            self._arm_wake_until(soonest_retry)

    def _tick(self) -> None:
        if self._shutdown:
            return

        now = time.time()

        # Smart Recovery pause countdown (e.g. HTTP 429 cooldown).
        if self._recovery_state.active and self._recovery_pause_until is not None:
            remaining = max(0, int(round(self._recovery_pause_until - now)))
            stats = self.db.get_queue_stats()
            self._recovery_state.remaining_seconds = remaining
            self._recovery_state.completed_count = stats["completed"]
            self._recovery_state.remaining_count = stats["remaining"]
            self._recovery_state.total_count = stats["total"]
            if self._ui_visible:
                self.recovery_changed.emit(self._recovery_state)

            if self._recovery_state.auto_resume_enabled:
                if remaining > 0:
                    if self._ui_visible:
                        self._emit_status(
                            "Auto Recovery",
                            f"WAITING – HTTP 429 cooldown. Auto-resume in {format_duration(remaining)} "
                            f"({stats['completed']}/{stats['total']} completed).",
                        )
                    self._arm_wake_until(self._recovery_pause_until)
                    return
                self._emit_log("info", "Smart Recovery cooldown finished — resuming queue.")
                self._clear_recovery("Cooldown completed; auto-resuming.")
                self._user_paused = False
            else:
                self._tick_timer.stop()
                if not self._ui_visible:
                    self.background_idle.emit()
                return

        if self._user_paused or self.is_downloading:
            self._tick_timer.stop()
            return

        # Inter-video polite delay countdown.
        if self._next_start_at is not None:
            remaining = self._next_start_at - now
            if remaining > 0.05:
                if self._ui_visible:
                    stats = self.db.get_queue_stats()
                    self._emit_status(
                        "Waiting",
                        f"WAITING – Next video in {max(1, int(round(remaining)))}s ({stats['completed']}/{stats['total']} completed).",
                    )
                self._arm_wake_until(self._next_start_at)
                return
            self._next_start_at = None

        next_item = self.db.get_next_pending_item(now_epoch=now)
        if next_item is not None:
            self._tick_timer.stop()
            self._start_item_download(next_item)
            return

        # If retries are pending in the future, sleep directly until soonest retry (or 1s if UI visible).
        soonest_retry = self.db.get_soonest_retry_at()
        if soonest_retry is not None:
            if self._ui_visible:
                wait_s = max(1, int(round(soonest_retry - now)))
                self._emit_status("Retrying", f"WAITING – Next retry attempt in {format_duration(wait_s)}.")
            self._arm_wake_until(soonest_retry)
            return

        # Completely idle — ZERO running timers!
        self._tick_timer.stop()
        stats = self.db.get_queue_stats()
        self._sync_startup_entry(stats)
        if stats["total"] > 0 and stats["remaining"] == 0:
            if stats["failed"] > 0:
                self._emit_status(
                    "Finished",
                    f"{stats['completed']} completed · {stats['failed']} failed · {stats['skipped']} skipped.",
                )
            else:
                self._emit_status(
                    "Completed",
                    f"All {stats['completed']} video(s) completed.",
                )
        else:
            self._emit_status("Ready", "Queue is empty. Paste a YouTube URL to begin.")

        # If running silently in background, exit immediately so zero battery/RAM is used.
        if not self._ui_visible and not self._checking_updates:
            self.background_idle.emit()

    # ---- Worker lifecycle -----------------------------------------------

    def _start_item_download(self, item: QueueItem) -> None:
        if item.id is None:
            return
        self._active_item = item
        adaptive = item.id in self._adaptive_items
        self.db.set_queue_item_status(
            item.id,
            ItemStatus.DOWNLOADING,
            retry_count=item.retry_count,
        )
        archive_path = resolve_archive_path(self.settings)
        mode_tag = " [adaptive]" if adaptive else ""
        self._emit_log(
            "info",
            f"Downloading #{item.playlist_index:03d}: {item.title}{mode_tag}",
        )
        self._emit_status("Downloading", f"#{item.playlist_index:03d} · {item.title}")
        self.queue_changed.emit()

        worker = _DownloadWorker(
            engine=self.engine,
            item=item,
            settings=self.settings,
            archive_path=archive_path,
            adaptive_mode=adaptive,
        )
        worker.progress.connect(self._on_download_progress)
        worker.log_line.connect(self._on_worker_log)
        worker.completed.connect(self._on_download_completed)
        self._active_worker = worker
        worker.start()

    def _on_download_progress(self, item_id: int, prog: DownloadProgress) -> None:
        now = time.monotonic()
        # Battery-friendly SQLite persistence: every 10s (15s on battery), plus >=99%.
        persist_interval = float(max(2, self.settings.progress_save_interval_seconds))
        if self.settings.battery_saver_mode and is_on_battery():
            persist_interval = max(persist_interval, 15.0)
        if now - self._last_progress_persist.get(item_id, 0.0) >= persist_interval or prog.percent >= 99.0:
            self._last_progress_persist[item_id] = now
            self.db.update_queue_item_progress(
                item_id=item_id,
                progress_percent=prog.percent,
                speed_bps=prog.speed_bps,
                eta_seconds=prog.eta_seconds,
                downloaded_bytes=prog.downloaded_bytes,
                total_bytes=prog.total_bytes,
                file_path=prog.filename,
            )

        # Skip all UI redraw signals when window is hidden/minimized or in silent background mode.
        if not self._ui_visible:
            return
        if now - self._last_ui_progress_emit.get(item_id, 0.0) >= 0.5 or prog.percent >= 99.0 or prog.status == "processing":
            self._last_ui_progress_emit[item_id] = now
            self.item_progress.emit(item_id, prog.percent, prog.speed_bps, prog.eta_seconds)
            self.item_stage.emit(item_id, prog.percent, prog.speed_bps, prog.eta_seconds, prog.stage or "")
            if prog.status == "processing" and prog.stage:
                self._emit_status("Merging", prog.stage)

    def _on_worker_log(self, level: str, message: str) -> None:
        self._emit_log(level, message)

    def _on_download_completed(self, item_id: int, result: DownloadResult) -> None:
        worker = self._active_worker
        item = self._active_item
        self._active_worker = None
        self._active_item = None
        if worker is not None:
            worker.deleteLater()

        if item is None:
            self.queue_changed.emit()
            return

        if self._shutdown:
            self.db.set_queue_item_status(item_id, ItemStatus.WAITING)
            return

        if result.cancelled:
            self.db.set_queue_item_status(item_id, ItemStatus.PAUSED)
            self._emit_log("info", f"Paused: {item.title}")
            self._emit_status("Paused", "Queue paused. Click Resume to continue from this video.")
            self.queue_changed.emit()
            return

        if result.throttled:
            self._handle_throttled(item, result.error_message)
            return

        if result.success:
            self._consecutive_429 = 0
            self._adaptive_items.discard(item_id)
            notes: list[str] = []
            if result.skipped_archive:
                notes.append("Already in archive")
            if result.embedded_subtitle_count > 0:
                notes.append(f"{result.embedded_subtitle_count} subtitle(s) embedded")
            if result.warning_message:
                notes.append(result.warning_message)
            note = " · ".join(notes)
            self.db.mark_item_completed(
                item=item,
                file_path=result.file_path,
                file_size_bytes=result.file_size_bytes,
                note=note,
            )
            self.db.append_archive_id(resolve_archive_path(self.settings), item.video_id)
            self._emit_log(
                "info",
                f"Completed #{item.playlist_index:03d}: {item.title}"
                + (f" ({note})" if note else ""),
            )
            self.history_changed.emit()
            self.playlists_changed.emit()
            self.queue_changed.emit()
            self._sync_startup_entry()
            self._schedule_inter_video_delay()
            self._tick()
            return

        self._handle_download_error(item, result)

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
        self, min_override: Optional[int] = None, max_override: Optional[int] = None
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

    # ---- Metadata extraction & playlist auto-update ---------------------

    def _on_extract_ok(
        self,
        extracted: ExtractedPlaylist,
        is_update: bool,
        playlist_id: Optional[int],
        preview_only: bool = False,
    ) -> None:
        self.extraction_busy.emit(False, "")
        if preview_only and not is_update:
            self._emit_log(
                "info",
                f"Analyzed '{extracted.title}' — {len(extracted.entries)} video(s) ready for selection.",
            )
            self._emit_status(
                "Ready",
                f"Analyzed '{extracted.title}' · {len(extracted.entries)} video(s) found.",
            )
            self.playlist_analyzed.emit(extracted)
            return

        archive_ids = self.db.sync_archive_file(resolve_archive_path(self.settings))
        base_dir = resolve_download_dir(self.settings)

        if extracted.is_playlist:
            out_dir = base_dir / sanitize_folder_name(extracted.title) if self.settings.use_playlist_subfolder else base_dir
            out_dir.mkdir(parents=True, exist_ok=True)
            chosen_quality = extracted.entries[0].quality if extracted.entries else self.settings.quality
            playlist = self.db.upsert_playlist(
                url=extracted.url,
                title=extracted.title,
                uploader=extracted.uploader,
                quality=chosen_quality,
                output_dir=str(out_dir),
                thumbnail_url=extracted.thumbnail_url,
                video_count=len(extracted.entries),
            )
            for item in extracted.entries:
                item.playlist_id = playlist.id
                item.playlist_title = playlist.title
                item.output_dir = str(out_dir)
                item.max_retries = self.settings.max_retries
        else:
            for item in extracted.entries:
                item.output_dir = str(base_dir)
                item.max_retries = self.settings.max_retries

        added, skipped = self.db.add_queue_items(
            extracted.entries, skip_archived_ids=archive_ids
        )
        if extracted.is_playlist:
            self.playlists_changed.emit()

        if is_update:
            if added > 0:
                self._emit_log("info", f"Playlist update '{extracted.title}': added {added} new video(s).")
                self.notification.emit("info", f"Found {added} new video(s) in '{extracted.title}'.")
                self._user_paused = False
            else:
                self._emit_log("info", f"Playlist update '{extracted.title}': up to date.")
            self.queue_changed.emit()
            self._schedule_next_playlist_update()
            return

        if added > 0:
            self._emit_log(
                "info",
                f"Queued {added} video(s) from '{extracted.title}'"
                + (f" ({skipped} skipped/already completed)." if skipped else "."),
            )
            self.notification.emit(
                "info",
                f"Added {added} video(s) to queue"
                + (f" ({skipped} already completed)." if skipped else "."),
            )
            self._user_paused = False
            self.queue_changed.emit()
            self._sync_startup_entry()
            self._tick()
        else:
            msg = (
                f"No new videos to add from '{extracted.title}' ({skipped} already completed or queued)."
            )
            self._emit_log("info", msg)
            self.notification.emit("info", msg)
            self.queue_changed.emit()
            self._emit_status("Ready", msg)

    def _on_extract_failed(self, url: str, error_msg: str, is_update: bool) -> None:
        self.extraction_busy.emit(False, "")
        classified = classify_error(error_msg)
        raw_snippet = (error_msg or "").replace("\n", " | ")[:350]
        self.db.log_traffic_event(
            "error",
            classified.category,
            f"Metadata extraction failed for {url}: {classified.summary}"
            + (f" [{raw_snippet}]" if raw_snippet else ""),
            action_taken="Notified user",
        )
        self._emit_log(
            "error",
            f"Failed to inspect URL: {classified.summary} {classified.recommendation}"
            + (f" (details: {raw_snippet})" if raw_snippet else ""),
        )
        if not is_update:
            self.analysis_failed.emit(url, f"{classified.summary}\n{classified.recommendation}")
        self.notification.emit(
            "error",
            f"{classified.summary}\n{classified.recommendation}"
            + (f"\n\nDetails: {raw_snippet}" if raw_snippet else ""),
        )
        if is_update:
            self._schedule_next_playlist_update()
        else:
            self._emit_status("Ready", classified.summary)

    def _schedule_next_playlist_update(self) -> None:
        if not self._update_check_queue or self._shutdown:
            self._checking_updates = False
            self._tick()
            return
        delay_s = max(5.0, self.backoff.inter_video_delay(self.settings.delay_min_seconds, self.settings.delay_max_seconds))
        self._emit_log("info", f"WAITING – Next playlist update check in {int(round(delay_s))}s (traffic protection).")
        QTimer.singleShot(int(delay_s * 1000), self._check_next_playlist_update)

    def _check_next_playlist_update(self) -> None:
        if not self._update_check_queue or self._shutdown:
            self._checking_updates = False
            self._tick()
            return
        pid = self._update_check_queue.pop(0)
        playlist = self.db.get_playlist(pid)
        if not playlist:
            self._check_next_playlist_update()
            return
        worker = _ExtractWorker(
            engine=self.engine,
            url=playlist.url,
            settings=self.settings,
            quality=playlist.quality or self.settings.quality,
            is_update=True,
            playlist_id=playlist.id,
        )
        worker.finished_ok.connect(self._on_extract_ok)
        worker.failed.connect(self._on_extract_failed)
        worker.finished.connect(lambda w=worker: self._cleanup_extract_worker(w))
        self._extract_workers.append(worker)
        worker.start()

    def _cleanup_extract_worker(self, worker: _ExtractWorker) -> None:
        if worker in self._extract_workers:
            self._extract_workers.remove(worker)
        worker.deleteLater()

    # ---- Emit helpers ---------------------------------------------------

    def _emit_status(self, badge: str, detail: str) -> None:
        self.status_changed.emit(badge, detail)

    def _emit_log(self, level: str, message: str) -> None:
        log_fn = {
            "warning": logger.warning,
            "error": logger.error,
        }.get(level, logger.info)
        log_fn(message)
        self.log_emitted.emit(level, message)
