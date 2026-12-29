"""SQLite WAL connection manager, schema DDL, migrations, and row mappers."""

from __future__ import annotations

import logging
import sqlite3
import threading
from pathlib import Path

from app.models import (
    HistoryEntry,
    PlaylistRecord,
    QueueItem,
    TrafficEvent,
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


class DatabaseConnection:
    """Thread-safe SQLite WAL connection and idempotent schema migration helper."""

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

