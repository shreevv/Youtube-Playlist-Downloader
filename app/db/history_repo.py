"""Completed videos, archive.txt sync, download history, and traffic event logs."""

from __future__ import annotations

import logging
from pathlib import Path

from app.db.connection import DatabaseConnection, _row_to_event, _row_to_history
from app.models import (
    ErrorCategory,
    HistoryEntry,
    TrafficEvent,
    utc_now_iso,
)

logger = logging.getLogger("yt_downloader.database")


class HistoryRepository:
    """Stores completed video IDs, download history, and traffic protection events."""

    def __init__(self, conn: DatabaseConnection) -> None:
        self._db = conn

    @property
    def _conn(self):
        return self._db._conn

    @property
    def _lock(self):
        return self._db._lock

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
