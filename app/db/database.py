"""Thread-safe SQLite Database facade composing focused repositories."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from app.db.connection import DatabaseConnection
from app.db.history_repo import HistoryRepository
from app.db.playlist_repo import PlaylistRepository
from app.db.queue_repo import QueueRepository
from app.db.settings_repo import SettingsRepository
from app.models import (
    AppSettings,
    ErrorCategory,
    HistoryEntry,
    ItemStatus,
    PlaylistRecord,
    QueueItem,
    TrafficEvent,
)


class Database:
    """Unified offline SQLite facade exposing settings, playlist, queue & history repos."""

    def __init__(self, db_path: Path) -> None:
        self.connection = DatabaseConnection(db_path)
        self.db_path = self.connection.db_path
        self._conn = self.connection._conn
        self._lock = self.connection._lock
        self.settings_repo = SettingsRepository(self.connection)
        self.playlists = PlaylistRepository(self.connection)
        self.history = HistoryRepository(self.connection)
        self.queue = QueueRepository(self.connection, self.history)

    def close(self) -> None:
        self.connection.close()

    # Settings
    def load_settings(self) -> AppSettings:
        return self.settings_repo.load_settings()

    def save_settings(self, settings: AppSettings) -> None:
        self.settings_repo.save_settings(settings)

    # Playlists (Watch Mode)
    def upsert_playlist(
        self,
        url: str,
        title: str,
        uploader: str = "",
        quality: str = "1080p",
        output_dir: str = "",
        thumbnail_url: str = "",
        video_count: int = 0,
        auto_update: bool | None = None,
    ) -> PlaylistRecord:
        return self.playlists.upsert_playlist(
            url=url,
            title=title,
            uploader=uploader,
            quality=quality,
            output_dir=output_dir,
            thumbnail_url=thumbnail_url,
            video_count=video_count,
            auto_update=auto_update,
        )

    def get_playlist(self, playlist_id: int) -> PlaylistRecord | None:
        return self.playlists.get_playlist(playlist_id)

    def list_playlists(self, auto_update_only: bool = False) -> list[PlaylistRecord]:
        return self.playlists.list_playlists(auto_update_only=auto_update_only)

    def set_playlist_auto_update(self, playlist_id: int, enabled: bool) -> None:
        self.playlists.set_playlist_auto_update(playlist_id, enabled)

    def refresh_playlist_counts(self, playlist_id: int) -> None:
        self.playlists.refresh_playlist_counts(playlist_id)

    def delete_playlist(self, playlist_id: int) -> None:
        self.playlists.delete_playlist(playlist_id)

    # Queue
    def add_queue_items(
        self,
        items: Iterable[QueueItem],
        skip_archived_ids: set[str] | None = None,
        allow_requeue_completed: bool = False,
    ) -> tuple[int, int]:
        return self.queue.add_queue_items(
            items,
            skip_archived_ids=skip_archived_ids,
            allow_requeue_completed=allow_requeue_completed,
        )

    def list_queue_items(self, statuses: Iterable[str] | None = None) -> list[QueueItem]:
        return self.queue.list_queue_items(statuses=statuses)

    def get_queue_item(self, item_id: int) -> QueueItem | None:
        return self.queue.get_queue_item(item_id)

    def get_next_pending_item(self, now_epoch: float | None = None) -> QueueItem | None:
        return self.queue.get_next_pending_item(now_epoch=now_epoch)

    def get_soonest_retry_at(self) -> float | None:
        return self.queue.get_soonest_retry_at()

    def update_queue_item_progress(
        self,
        item_id: int,
        progress_percent: float,
        speed_bps: float = 0.0,
        eta_seconds: int | None = None,
        downloaded_bytes: int = 0,
        total_bytes: int = 0,
        file_path: str = "",
    ) -> None:
        self.queue.update_queue_item_progress(
            item_id=item_id,
            progress_percent=progress_percent,
            speed_bps=speed_bps,
            eta_seconds=eta_seconds,
            downloaded_bytes=downloaded_bytes,
            total_bytes=total_bytes,
            file_path=file_path,
        )

    def set_queue_item_status(
        self,
        item_id: int,
        status: ItemStatus,
        error_category: ErrorCategory = ErrorCategory.NONE,
        error_message: str = "",
        next_retry_at: float | None = None,
        retry_count: int | None = None,
    ) -> None:
        self.queue.set_queue_item_status(
            item_id=item_id,
            status=status,
            error_category=error_category,
            error_message=error_message,
            next_retry_at=next_retry_at,
            retry_count=retry_count,
        )

    def mark_item_completed(
        self,
        item: QueueItem,
        file_path: str = "",
        file_size_bytes: int = 0,
        note: str = "",
    ) -> None:
        self.queue.mark_item_completed(
            item,
            file_path=file_path,
            file_size_bytes=file_size_bytes,
            note=note,
        )

    def mark_item_terminal_error(
        self,
        item: QueueItem,
        status: ItemStatus,
        error_category: ErrorCategory,
        error_message: str,
    ) -> None:
        self.queue.mark_item_terminal_error(
            item,
            status=status,
            error_category=error_category,
            error_message=error_message,
        )

    def reset_interrupted_downloads(self) -> int:
        return self.queue.reset_interrupted_downloads()

    def pause_all_active(self) -> int:
        return self.queue.pause_all_active()

    def resume_paused_items(self) -> int:
        return self.queue.resume_paused_items()

    def requeue_failed_items(
        self,
        item_ids: list[int] | None = None,
        include_skipped: bool = False,
    ) -> int:
        return self.queue.requeue_failed_items(item_ids=item_ids, include_skipped=include_skipped)

    def remove_queue_item(self, item_id: int) -> None:
        self.queue.remove_queue_item(item_id)

    def clear_completed_items(self) -> int:
        return self.queue.clear_completed_items()

    def get_queue_stats(self) -> dict[str, int]:
        return self.queue.get_queue_stats()

    # Completed, archive, history & traffic logs
    def get_completed_video_ids(self) -> set[str]:
        return self.history.get_completed_video_ids()

    def is_video_completed(self, video_id: str) -> bool:
        return self.history.is_video_completed(video_id)

    def sync_archive_file(self, archive_path: Path | str) -> set[str]:
        return self.history.sync_archive_file(archive_path)

    def append_archive_id(self, archive_path: Path | str, video_id: str) -> None:
        self.history.append_archive_id(archive_path, video_id)

    def list_history(
        self,
        search: str = "",
        status: str = "",
        limit: int = 500,
    ) -> list[HistoryEntry]:
        return self.history.list_history(search=search, status=status, limit=limit)

    def clear_history(self) -> int:
        return self.history.clear_history()

    def log_traffic_event(
        self,
        level: str,
        category: ErrorCategory | str,
        message: str,
        action_taken: str = "",
        video_id: str = "",
    ) -> TrafficEvent:
        return self.history.log_traffic_event(
            level=level,
            category=category,
            message=message,
            action_taken=action_taken,
            video_id=video_id,
        )

    def list_traffic_events(self, limit: int = 200) -> list[TrafficEvent]:
        return self.history.list_traffic_events(limit=limit)

    def clear_traffic_events(self) -> int:
        return self.history.clear_traffic_events()
