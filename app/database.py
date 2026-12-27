"""Thread-safe SQLite persistence and archive.txt synchronization."""

from __future__ import annotations

from dataclasses import asdict
import json
import logging
from pathlib import Path
import sqlite3
import threading
from typing import Iterable, Optional

from app.config import get_default_archive_path, get_default_download_dir
from app.models import (
    AppSettings,
    ErrorCategory,
    HistoryEntry,
    ItemStatus,
    PlaylistRecord,
    QueueItem,
    TrafficEvent,
    utc_now_iso,
)

logger = logging.getLogger("yt_downloader.database")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    uploader TEXT NOT NULL DEFAULT '',
    quality TEXT NOT NULL DEFAULT '1080p',
    output_dir TEXT NOT NULL DEFAULT '',
    thumbnail_url TEXT NOT NULL DEFAULT '',
    video_count INTEGER NOT NULL DEFAULT 0,
    completed_count INTEGER NOT NULL DEFAULT 0,
    auto_update INTEGER NOT NULL DEFAULT 0,
    last_checked_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS queue_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    playlist_id INTEGER,
    playlist_title TEXT NOT NULL DEFAULT '',
    video_id TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    uploader TEXT NOT NULL DEFAULT '',
    playlist_index INTEGER NOT NULL DEFAULT 1,
    duration_seconds INTEGER,
    thumbnail_url TEXT NOT NULL DEFAULT '',
    quality TEXT NOT NULL DEFAULT '1080p',
    output_dir TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'waiting',
    progress_percent REAL NOT NULL DEFAULT 0.0,
    speed_bps REAL NOT NULL DEFAULT 0.0,
    eta_seconds INTEGER,
    downloaded_bytes INTEGER NOT NULL DEFAULT 0,
    total_bytes INTEGER NOT NULL DEFAULT 0,
    file_path TEXT NOT NULL DEFAULT '',
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 4,
    next_retry_at REAL,
    error_category TEXT NOT NULL DEFAULT 'none',
    error_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (playlist_id) REFERENCES playlists(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_queue_order
    ON queue_items (COALESCE(playlist_id, 0), playlist_index, id);

CREATE INDEX IF NOT EXISTS idx_queue_status
    ON queue_items (status);

CREATE INDEX IF NOT EXISTS idx_queue_video_id
    ON queue_items (video_id);

CREATE TABLE IF NOT EXISTS completed_videos (
    video_id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL DEFAULT '',
    quality TEXT NOT NULL DEFAULT '',
    completed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_id TEXT NOT NULL,
    playlist_id INTEGER,
    playlist_title TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    quality TEXT NOT NULL,
    file_path TEXT NOT NULL DEFAULT '',
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    error_category TEXT NOT NULL DEFAULT 'none',
    error_message TEXT NOT NULL DEFAULT '',
    downloaded_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_history_time
    ON history (downloaded_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS traffic_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    level TEXT NOT NULL,
    category TEXT NOT NULL,
    video_id TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    action_taken TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_traffic_time
    ON traffic_events (id DESC);
"""


def _row_to_queue_item(row: sqlite3.Row) -> QueueItem:
    return QueueItem(
        id=row["id"],
        playlist_id=row["playlist_id"],
        playlist_title=row["playlist_title"],
        video_id=row["video_id"],
        url=row["url"],
        title=row["title"],
        uploader=row["uploader"],
        playlist_index=row["playlist_index"],
        duration_seconds=row["duration_seconds"],
        thumbnail_url=row["thumbnail_url"] if "thumbnail_url" in row.keys() else "",
        quality=row["quality"],
        output_dir=row["output_dir"],
        status=row["status"],
        progress_percent=row["progress_percent"],
        speed_bps=row["speed_bps"],
        eta_seconds=row["eta_seconds"],
        downloaded_bytes=row["downloaded_bytes"],
        total_bytes=row["total_bytes"],
        file_path=row["file_path"],
        retry_count=row["retry_count"],
        max_retries=row["max_retries"],
        next_retry_at=row["next_retry_at"],
        error_category=row["error_category"],
        error_message=row["error_message"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
    )


def _row_to_playlist(row: sqlite3.Row) -> PlaylistRecord:
    return PlaylistRecord(
        id=row["id"],
        url=row["url"],
        title=row["title"],
        uploader=row["uploader"],
        quality=row["quality"],
        output_dir=row["output_dir"],
        thumbnail_url=row["thumbnail_url"] if "thumbnail_url" in row.keys() else "",
        video_count=row["video_count"],
        completed_count=row["completed_count"],
        auto_update=bool(row["auto_update"]),
        last_checked_at=row["last_checked_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_history(row: sqlite3.Row) -> HistoryEntry:
    return HistoryEntry(
        id=row["id"],
        video_id=row["video_id"],
        playlist_id=row["playlist_id"],
        playlist_title=row["playlist_title"],
        title=row["title"],
        url=row["url"],
        quality=row["quality"],
        file_path=row["file_path"],
        file_size_bytes=row["file_size_bytes"],
        status=row["status"],
        error_category=row["error_category"],
        error_message=row["error_message"],
        downloaded_at=row["downloaded_at"],
    )


def _row_to_event(row: sqlite3.Row) -> TrafficEvent:
    return TrafficEvent(
        id=row["id"],
        timestamp=row["timestamp"],
        level=row["level"],
        category=row["category"],
        video_id=row["video_id"],
        message=row["message"],
        action_taken=row["action_taken"],
    )


class Database:
    """Thread-safe SQLite manager for queue, history, playlists, and archive sync."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._initialize()

    def _initialize(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.execute("PRAGMA busy_timeout=5000;")
            self._conn.executescript(SCHEMA_SQL)
            # Safe additive migrations for existing user databases.
            for tbl in ("playlists", "queue_items"):
                cols = {r["name"] for r in self._conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
                if "thumbnail_url" not in cols:
                    self._conn.execute(f"ALTER TABLE {tbl} ADD COLUMN thumbnail_url TEXT NOT NULL DEFAULT ''")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ---- Settings -------------------------------------------------------

    def load_settings(self) -> AppSettings:
        defaults = AppSettings(
            download_dir=str(get_default_download_dir()),
            archive_file=str(get_default_archive_path()),
        )
        data = asdict(defaults)
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        for row in rows:
            key = row["key"]
            if key in data:
                try:
                    data[key] = json.loads(row["value"])
                except (ValueError, TypeError):
                    data[key] = row["value"]
        settings = AppSettings(**data)
        if not settings.download_dir:
            settings.download_dir = str(get_default_download_dir())
        if not settings.archive_file:
            settings.archive_file = str(get_default_archive_path())
        return settings.normalized()

    def save_settings(self, settings: AppSettings) -> None:
        normalized = settings.normalized()
        payload = asdict(normalized)
        with self._lock:
            self._conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(k, json.dumps(v)) for k, v in payload.items()],
            )
            self._conn.commit()

    # ---- Playlists ------------------------------------------------------

    def upsert_playlist(
        self,
        url: str,
        title: str,
        uploader: str = "",
        quality: str = "1080p",
        output_dir: str = "",
        thumbnail_url: str = "",
        video_count: int = 0,
        auto_update: Optional[bool] = None,
    ) -> PlaylistRecord:
        now = utc_now_iso()
        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM playlists WHERE url = ?", (url,)
            ).fetchone()
            if existing:
                new_auto = int(existing["auto_update"]) if auto_update is None else int(auto_update)
                thumb = thumbnail_url or (existing["thumbnail_url"] if "thumbnail_url" in existing.keys() else "")
                self._conn.execute(
                    """
                    UPDATE playlists
                    SET title = ?, uploader = ?, quality = ?, output_dir = ?,
                        thumbnail_url = ?, video_count = ?, auto_update = ?,
                        last_checked_at = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (title, uploader, quality, output_dir, thumb, video_count, new_auto, now, now, existing["id"]),
                )
                self._conn.commit()
                row = self._conn.execute(
                    "SELECT * FROM playlists WHERE id = ?", (existing["id"],)
                ).fetchone()
                return _row_to_playlist(row)

            cur = self._conn.execute(
                """
                INSERT INTO playlists (
                    url, title, uploader, quality, output_dir, thumbnail_url,
                    video_count, completed_count, auto_update,
                    last_checked_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (url, title, uploader, quality, output_dir, thumbnail_url, video_count, int(bool(auto_update)), now, now, now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM playlists WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return _row_to_playlist(row)

    def get_playlist(self, playlist_id: int) -> Optional[PlaylistRecord]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM playlists WHERE id = ?", (playlist_id,)
            ).fetchone()
            return _row_to_playlist(row) if row else None

    def list_playlists(self, auto_update_only: bool = False) -> list[PlaylistRecord]:
        query = "SELECT * FROM playlists"
        if auto_update_only:
            query += " WHERE auto_update = 1"
        query += " ORDER BY updated_at DESC, id DESC"
        with self._lock:
            rows = self._conn.execute(query).fetchall()
            return [_row_to_playlist(r) for r in rows]

    def set_playlist_auto_update(self, playlist_id: int, enabled: bool) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE playlists SET auto_update = ?, updated_at = ? WHERE id = ?",
                (int(enabled), utc_now_iso(), playlist_id),
            )
            self._conn.commit()

    def refresh_playlist_counts(self, playlist_id: int) -> None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed
                FROM queue_items
                WHERE playlist_id = ?
                """,
                (playlist_id,),
            ).fetchone()
            total = int(row["total"] or 0)
            completed = int(row["completed"] or 0)
            self._conn.execute(
                "UPDATE playlists SET video_count = MAX(video_count, ?), completed_count = ?, updated_at = ? WHERE id = ?",
                (total, completed, utc_now_iso(), playlist_id),
            )
            self._conn.commit()

    def delete_playlist(self, playlist_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
            self._conn.commit()

    # ---- Queue items ----------------------------------------------------

    def add_queue_items(
        self,
        items: Iterable[QueueItem],
        skip_archived_ids: Optional[set[str]] = None,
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

    def list_queue_items(self, statuses: Optional[Iterable[str]] = None) -> list[QueueItem]:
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

    def get_queue_item(self, item_id: int) -> Optional[QueueItem]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM queue_items WHERE id = ?", (item_id,)
            ).fetchone()
            return _row_to_queue_item(row) if row else None

    def get_next_pending_item(self, now_epoch: Optional[float] = None) -> Optional[QueueItem]:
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

    def get_soonest_retry_at(self) -> Optional[float]:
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
        eta_seconds: Optional[int] = None,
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
        next_retry_at: Optional[float] = None,
        retry_count: Optional[int] = None,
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
        item_ids: Optional[list[int]] = None,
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

    # ---- Archive sync ---------------------------------------------------

    def get_completed_video_ids(self) -> set[str]:
        with self._lock:
            rows = self._conn.execute("SELECT video_id FROM completed_videos").fetchall()
            return {r["video_id"] for r in rows}

    def is_video_completed(self, video_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM completed_videos WHERE video_id = ?", (video_id,)
            ).fetchone()
            return row is not None

    def sync_archive_file(self, archive_path: Path | str) -> set[str]:
        """Synchronize completed video IDs bidirectionally with yt-dlp archive.txt."""
        path = Path(archive_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        file_ids: set[str] = set()
        if path.exists():
            try:
                for raw in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = raw.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split()
                    if len(parts) >= 2:
                        extractor = parts[0].lower()
                        if extractor in {"youtube", "youtubetab"}:
                            file_ids.add(parts[1])
                    elif len(parts) == 1:
                        file_ids.add(parts[0])
            except OSError as exc:
                logger.warning("Failed reading archive file %s: %s", path, exc)

        now = utc_now_iso()
        with self._lock:
            db_ids = {
                r["video_id"]
                for r in self._conn.execute("SELECT video_id FROM completed_videos").fetchall()
            }
            missing_in_db = file_ids - db_ids
            if missing_in_db:
                self._conn.executemany(
                    "INSERT OR IGNORE INTO completed_videos (video_id, title, file_path, quality, completed_at) "
                    "VALUES (?, '', '', '', ?)",
                    [(vid, now) for vid in missing_in_db],
                )
                self._conn.commit()

            all_ids = db_ids | file_ids
            missing_in_file = all_ids - file_ids
            if missing_in_file:
                try:
                    existing_ends_nl = True
                    if path.exists() and path.stat().st_size > 0:
                        with path.open("rb") as fh:
                            fh.seek(-1, 2)
                            existing_ends_nl = fh.read(1) in {b"\n", b"\r"}
                    with path.open("a", encoding="utf-8") as fh:
                        if not existing_ends_nl:
                            fh.write("\n")
                        for vid in sorted(missing_in_file):
                            fh.write(f"youtube {vid}\n")
                except OSError as exc:
                    logger.warning("Failed updating archive file %s: %s", path, exc)

        return all_ids

    def append_archive_id(self, archive_path: Path | str, video_id: str) -> None:
        if not video_id:
            return
        path = Path(archive_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = f"youtube {video_id}"
        with self._lock:
            try:
                existing = set()
                if path.exists():
                    existing = {
                        ln.strip()
                        for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines()
                        if ln.strip()
                    }
                if entry not in existing:
                    with path.open("a", encoding="utf-8") as fh:
                        fh.write(entry + "\n")
            except OSError as exc:
                logger.warning("Failed appending to archive %s: %s", path, exc)

    # ---- History --------------------------------------------------------

    def list_history(
        self, search: str = "", status: str = "", limit: int = 500
    ) -> list[HistoryEntry]:
        clauses: list[str] = []
        params: list[object] = []
        if search and search.strip():
            like = f"%{search.strip()}%"
            clauses.append("(title LIKE ? OR playlist_title LIKE ? OR video_id LIKE ? OR error_message LIKE ?)")
            params.extend([like, like, like, like])
        if status and status.strip() and status != "all":
            clauses.append("status = ?")
            params.append(status.strip())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM history {where} ORDER BY downloaded_at DESC, id DESC LIMIT ?"
        params.append(max(1, min(5000, int(limit))))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [_row_to_history(r) for r in rows]

    def clear_history(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM history")
            self._conn.commit()
            return int(cur.rowcount or 0)

    # ---- Traffic events -------------------------------------------------

    def log_traffic_event(
        self,
        level: str,
        category: ErrorCategory | str,
        message: str,
        action_taken: str = "",
        video_id: str = "",
    ) -> TrafficEvent:
        cat_value = category.value if isinstance(category, ErrorCategory) else str(category)
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO traffic_events (timestamp, level, category, video_id, message, action_taken)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (now, level, cat_value, video_id, message, action_taken),
            )
            self._conn.commit()
            return TrafficEvent(
                id=cur.lastrowid,
                timestamp=now,
                level=level,
                category=cat_value,
                video_id=video_id,
                message=message,
                action_taken=action_taken,
            )

    def list_traffic_events(self, limit: int = 200) -> list[TrafficEvent]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM traffic_events ORDER BY id DESC LIMIT ?",
                (max(1, min(2000, int(limit))),),
            ).fetchall()
            return [_row_to_event(r) for r in rows]

    def clear_traffic_events(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM traffic_events")
            self._conn.commit()
            return int(cur.rowcount or 0)
