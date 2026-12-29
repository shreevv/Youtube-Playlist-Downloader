"""Playlist Sync (Watch Mode) mixin — checks tracked playlists sequentially."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer

from app.queue.workers import _ExtractWorker

logger = logging.getLogger("yt_downloader.queue")


class PlaylistSyncMixin:
    """Manages polite, sequential Watch Mode checks for newly added playlist videos."""

    def check_playlist_updates(self, playlist_ids: list[int] | None = None) -> None:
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

    def _configure_auto_update_timer(self) -> None:
        self._auto_update_timer.stop()
        # Never keep a periodic update timer alive in silent background resume mode.
        if self.settings.auto_update_playlists and not self._auto_resume_on_boot:
            interval_ms = max(5, self.settings.auto_update_interval_minutes) * 60 * 1000
            self._auto_update_timer.setInterval(interval_ms)
            self._auto_update_timer.start()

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
