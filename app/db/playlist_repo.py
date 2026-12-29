"""Tracked playlist repository (including Watch Mode auto-update metadata)."""

from __future__ import annotations

from app.db.connection import DatabaseConnection, _row_to_playlist
from app.models import PlaylistRecord, utc_now_iso


class PlaylistRepository:
    """CRUD operations and counts for tracked YouTube playlists."""

    def __init__(self, conn: DatabaseConnection) -> None:
        self._db = conn

    @property
    def _conn(self):
        return self._db._conn

    @property
    def _lock(self):
        return self._db._lock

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

    def get_playlist(self, playlist_id: int) -> PlaylistRecord | None:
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
