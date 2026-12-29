"""Queue item repository preserving exact playlist ordering and retry state."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from app.db.connection import DatabaseConnection, _row_to_queue_item
from app.models import ErrorCategory, ItemStatus, QueueItem, utc_now_iso


class QueueRepository:
    """Atomic queue persistence, recovery transitions, and stats queries."""

    def __init__(self, conn: DatabaseConnection, history_repo) -> None:
        self._db = conn
        self._history = history_repo

    @property
    def _conn(self):
        return self._db._conn

    @property
    def _lock(self):
        return self._db._lock

    def get_completed_video_ids(self) -> set[str]:
        return self._history.get_completed_video_ids()

    def refresh_playlist_counts(self, playlist_id: int) -> None:
        from app.db.playlist_repo import PlaylistRepository

        PlaylistRepository(self._db).refresh_playlist_counts(playlist_id)

    def append_archive_id(self, archive_path: Path, video_id: str) -> None:
        self._history.append_archive_id(archive_path, video_id)

    def add_queue_items(
        self,
        items: Iterable[QueueItem],
        skip_archived_ids: set[str] | None = None,
        allow_requeue_completed: bool = False,
    ) -> tuple[int, int]:
        """Insert items sequentially while preserving playlist ordering.

        Returns (added_count, skipped_count).
        """
        archived = skip_archived_ids or set()
        now = utc_now_iso()
        added = 0
        skipped = 0

        with self._lock:
            completed_rows = self._conn.execute(
                "SELECT video_id FROM completed_videos"
            ).fetchall()
            completed_ids = {r["video_id"] for r in completed_rows} | archived

            touched_playlists: set[int] = set()
            for item in items:
                if item.playlist_id is not None:
                    exists = self._conn.execute(
                        "SELECT id, status FROM queue_items WHERE playlist_id = ? AND video_id = ?",
                        (item.playlist_id, item.video_id),
                    ).fetchone()
                else:
                    exists = self._conn.execute(
                        "SELECT id, status FROM queue_items WHERE playlist_id IS NULL AND video_id = ? "
                        "AND status IN ('waiting', 'downloading', 'retrying', 'paused')",
                        (item.video_id,),
                    ).fetchone()

                if exists:
                    skipped += 1
                    continue

                is_already_done = (not allow_requeue_completed) and (item.video_id in completed_ids)
                status = ItemStatus.COMPLETED.value if is_already_done else item.status
                progress = 100.0 if is_already_done else item.progress_percent
                completed_at = now if is_already_done else item.completed_at

                if is_already_done:
                    # Keep archived playlist entries visible as Completed only for playlists.
                    if item.playlist_id is None:
                        skipped += 1
                        continue
                    skipped += 1

                self._conn.execute(
                    """
                    INSERT INTO queue_items (
                        playlist_id, playlist_title, video_id, url, title, uploader,
                        playlist_index, duration_seconds, thumbnail_url, quality, output_dir,
                        status, progress_percent, speed_bps, eta_seconds,
                        downloaded_bytes, total_bytes, file_path,
                        retry_count, max_retries, next_retry_at,
                        error_category, error_message, created_at, updated_at, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.playlist_id,
                        item.playlist_title,
                        item.video_id,
                        item.url,
                        item.title,
                        item.uploader,
                        item.playlist_index,
                        item.duration_seconds,
                        item.thumbnail_url,
                        item.quality,
                        item.output_dir,
                        status,
                        progress,
                        0.0,
                        None,
                        0,
                        0,
                        item.file_path,
                        0,
                        item.max_retries,
                        None,
                        ErrorCategory.NONE.value,
                        "Already in archive" if is_already_done else "",
                        now,
                        now,
                        completed_at,
                    ),
                )
                if not is_already_done:
                    added += 1
                if item.playlist_id is not None:
                    touched_playlists.add(item.playlist_id)

            self._conn.commit()
            for pid in touched_playlists:
                self.refresh_playlist_counts(pid)

        return added, skipped

    def list_queue_items(self, statuses: Iterable[str] | None = None) -> list[QueueItem]:
        with self._lock:
            if statuses:
                status_list = list(statuses)
                placeholders = ",".join("?" for _ in status_list)
                rows = self._conn.execute(
                    f"SELECT * FROM queue_items WHERE status IN ({placeholders}) "
                    "ORDER BY COALESCE(playlist_id, 0), playlist_index, id",
                    status_list,
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM queue_items "
                    "ORDER BY COALESCE(playlist_id, 0), playlist_index, id"
                ).fetchall()
            return [_row_to_queue_item(r) for r in rows]

    def get_queue_item(self, item_id: int) -> QueueItem | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM queue_items WHERE id = ?", (item_id,)
            ).fetchone()
            return _row_to_queue_item(row) if row else None

    def get_next_pending_item(self, now_epoch: float | None = None) -> QueueItem | None:
        """Return the next sequential item ready to download."""
        with self._lock:
            if now_epoch is None:
                row = self._conn.execute(
                    """
                    SELECT * FROM queue_items
                    WHERE status IN ('waiting', 'retrying')
                    ORDER BY
                        CASE WHEN status = 'retrying' THEN 0 ELSE 1 END,
                        COALESCE(playlist_id, 0),
                        playlist_index,
                        id
                    LIMIT 1
                    """
                ).fetchone()
            else:
                row = self._conn.execute(
                    """
                    SELECT * FROM queue_items
                    WHERE status = 'waiting'
                       OR (status = 'retrying' AND (next_retry_at IS NULL OR next_retry_at <= ?))
                    ORDER BY
                        CASE WHEN status = 'retrying' THEN 0 ELSE 1 END,
                        COALESCE(playlist_id, 0),
                        playlist_index,
                        id
                    LIMIT 1
                    """,
                    (now_epoch,),
                ).fetchone()
            return _row_to_queue_item(row) if row else None

    def get_soonest_retry_at(self) -> float | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT MIN(next_retry_at) AS t FROM queue_items WHERE status = 'retrying' AND next_retry_at IS NOT NULL"
            ).fetchone()
            return float(row["t"]) if row and row["t"] is not None else None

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
        with self._lock:
            if file_path:
                self._conn.execute(
                    """
                    UPDATE queue_items
                    SET progress_percent = ?, speed_bps = ?, eta_seconds = ?,
                        downloaded_bytes = ?, total_bytes = ?, file_path = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        max(0.0, min(100.0, float(progress_percent))),
                        max(0.0, float(speed_bps)),
                        eta_seconds,
                        int(downloaded_bytes),
                        int(total_bytes),
                        file_path,
                        utc_now_iso(),
                        item_id,
                    ),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE queue_items
                    SET progress_percent = ?, speed_bps = ?, eta_seconds = ?,
                        downloaded_bytes = ?, total_bytes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        max(0.0, min(100.0, float(progress_percent))),
                        max(0.0, float(speed_bps)),
                        eta_seconds,
                        int(downloaded_bytes),
                        int(total_bytes),
                        utc_now_iso(),
                        item_id,
                    ),
                )
            self._conn.commit()

    def set_queue_item_status(
        self,
        item_id: int,
        status: ItemStatus,
        error_category: ErrorCategory = ErrorCategory.NONE,
        error_message: str = "",
        next_retry_at: float | None = None,
        retry_count: int | None = None,
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            if retry_count is None:
                self._conn.execute(
                    """
                    UPDATE queue_items
                    SET status = ?, error_category = ?, error_message = ?,
                        next_retry_at = ?, speed_bps = 0.0, eta_seconds = NULL, updated_at = ?
                    WHERE id = ?
                    """,
                    (status.value, error_category.value, error_message, next_retry_at, now, item_id),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE queue_items
                    SET status = ?, error_category = ?, error_message = ?,
                        next_retry_at = ?, retry_count = ?, speed_bps = 0.0, eta_seconds = NULL, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        status.value,
                        error_category.value,
                        error_message,
                        next_retry_at,
                        int(retry_count),
                        now,
                        item_id,
                    ),
                )
            self._conn.commit()

    def mark_item_completed(
        self,
        item: QueueItem,
        file_path: str = "",
        file_size_bytes: int = 0,
        note: str = "",
    ) -> None:
        now = utc_now_iso()
        final_path = file_path or item.file_path
        if file_size_bytes <= 0 and final_path:
            try:
                p = Path(final_path)
                if p.exists():
                    file_size_bytes = p.stat().st_size
            except OSError:
                file_size_bytes = 0

        with self._lock:
            self._conn.execute(
                """
                UPDATE queue_items
                SET status = ?, progress_percent = 100.0, speed_bps = 0.0,
                    eta_seconds = NULL, file_path = ?, next_retry_at = NULL,
                    error_category = ?, error_message = ?, updated_at = ?, completed_at = ?
                WHERE id = ?
                """,
                (
                    ItemStatus.COMPLETED.value,
                    final_path,
                    ErrorCategory.NONE.value,
                    note,
                    now,
                    now,
                    item.id,
                ),
            )
            self._conn.execute(
                """
                INSERT INTO completed_videos (video_id, title, file_path, quality, completed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(video_id) DO UPDATE SET
                    title = excluded.title,
                    file_path = CASE WHEN excluded.file_path != '' THEN excluded.file_path ELSE completed_videos.file_path END,
                    quality = excluded.quality,
                    completed_at = excluded.completed_at
                """,
                (item.video_id, item.title, final_path, item.quality, now),
            )
            self._conn.execute(
                """
                INSERT INTO history (
                    video_id, playlist_id, playlist_title, title, url, quality,
                    file_path, file_size_bytes, status, error_category, error_message, downloaded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.video_id,
                    item.playlist_id,
                    item.playlist_title,
                    item.title,
                    item.url,
                    item.quality,
                    final_path,
                    int(file_size_bytes),
                    ItemStatus.COMPLETED.value,
                    ErrorCategory.NONE.value,
                    note,
                    now,
                ),
            )
            self._conn.commit()
            if item.playlist_id is not None:
                self.refresh_playlist_counts(item.playlist_id)

    def mark_item_terminal_error(
        self,
        item: QueueItem,
        status: ItemStatus,
        error_category: ErrorCategory,
        error_message: str,
    ) -> None:
        """Record a final Failed or Skipped status in queue and history."""
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                UPDATE queue_items
                SET status = ?, speed_bps = 0.0, eta_seconds = NULL, next_retry_at = NULL,
                    error_category = ?, error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (status.value, error_category.value, error_message, now, item.id),
            )
            self._conn.execute(
                """
                INSERT INTO history (
                    video_id, playlist_id, playlist_title, title, url, quality,
                    file_path, file_size_bytes, status, error_category, error_message, downloaded_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (
                    item.video_id,
                    item.playlist_id,
                    item.playlist_title,
                    item.title,
                    item.url,
                    item.quality,
                    item.file_path,
                    status.value,
                    error_category.value,
                    error_message,
                    now,
                ),
            )
            self._conn.commit()
            if item.playlist_id is not None:
                self.refresh_playlist_counts(item.playlist_id)

    def reset_interrupted_downloads(self) -> int:
        """Convert any in-flight downloads back to Waiting on application restart."""
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE queue_items
                SET status = ?, speed_bps = 0.0, eta_seconds = NULL, next_retry_at = NULL, updated_at = ?
                WHERE status IN ('downloading', 'retrying')
                """,
                (ItemStatus.WAITING.value, utc_now_iso()),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def pause_all_active(self) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE queue_items
                SET status = ?, speed_bps = 0.0, eta_seconds = NULL, updated_at = ?
                WHERE status IN ('downloading', 'retrying')
                """,
                (ItemStatus.PAUSED.value, utc_now_iso()),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def resume_paused_items(self) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE queue_items
                SET status = ?, next_retry_at = NULL, updated_at = ?
                WHERE status = 'paused'
                """,
                (ItemStatus.WAITING.value, utc_now_iso()),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def requeue_failed_items(
        self,
        item_ids: list[int] | None = None,
        include_skipped: bool = False,
    ) -> int:
        now = utc_now_iso()
        target_statuses = ["failed", "skipped"] if include_skipped else ["failed"]
        placeholders = ",".join("?" for _ in target_statuses)
        with self._lock:
            if item_ids:
                id_placeholders = ",".join("?" for _ in item_ids)
                cur = self._conn.execute(
                    f"""
                    UPDATE queue_items
                    SET status = 'waiting', retry_count = 0, next_retry_at = NULL,
                        error_category = 'none', error_message = '', progress_percent = 0.0,
                        speed_bps = 0.0, eta_seconds = NULL, updated_at = ?
                    WHERE id IN ({id_placeholders}) AND status != 'completed'
                    """,
                    [now, *item_ids],
                )
            else:
                cur = self._conn.execute(
                    f"""
                    UPDATE queue_items
                    SET status = 'waiting', retry_count = 0, next_retry_at = NULL,
                        error_category = 'none', error_message = '', progress_percent = 0.0,
                        speed_bps = 0.0, eta_seconds = NULL, updated_at = ?
                    WHERE status IN ({placeholders})
                    """,
                    [now, *target_statuses],
                )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def remove_queue_item(self, item_id: int) -> None:
        with self._lock:
            row = self._conn.execute(
                "SELECT playlist_id FROM queue_items WHERE id = ?", (item_id,)
            ).fetchone()
            self._conn.execute("DELETE FROM queue_items WHERE id = ?", (item_id,))
            self._conn.commit()
            if row and row["playlist_id"] is not None:
                self.refresh_playlist_counts(row["playlist_id"])

    def clear_completed_items(self) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM queue_items WHERE status = 'completed'"
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def get_queue_stats(self) -> dict[str, int]:
        stats = {
            "total": 0,
            "completed": 0,
            "waiting": 0,
            "downloading": 0,
            "retrying": 0,
            "paused": 0,
            "failed": 0,
            "skipped": 0,
            "remaining": 0,
        }
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM queue_items GROUP BY status"
            ).fetchall()
        for row in rows:
            s = row["status"]
            cnt = int(row["cnt"])
            stats["total"] += cnt
            if s in stats:
                stats[s] = cnt
        stats["remaining"] = (
            stats["waiting"]
            + stats["downloading"]
            + stats["retrying"]
            + stats["paused"]
        )
        return stats
