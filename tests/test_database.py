"""Unit tests for SQLite persistence, queue ordering, history, and archive sync."""

from __future__ import annotations

from pathlib import Path

from app.database import Database
from app.models import AppSettings, ErrorCategory, ItemStatus, QueueItem


def test_settings_roundtrip_and_normalization(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    settings = AppSettings(
        download_dir=str(tmp_path / "downloads"),
        archive_file=str(tmp_path / "archive.txt"),
        quality="2160p",
        delay_min_seconds=12,
        delay_max_seconds=4,  # should normalize >= min
        max_retries=99,  # should clamp <= 15
        cookie_source="firefox",
    )
    db.save_settings(settings)
    loaded = db.load_settings()

    assert loaded.quality == "2160p"
    assert loaded.delay_min_seconds == 12
    assert loaded.delay_max_seconds == 12
    assert loaded.max_retries == 15
    assert loaded.cookie_source == "firefox"
    db.close()


def test_playlist_order_and_archive_sync(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    archive = tmp_path / "archive.txt"
    archive.write_text("youtube vid_done\n", encoding="utf-8")

    archived_ids = db.sync_archive_file(archive)
    assert "vid_done" in archived_ids
    assert db.is_video_completed("vid_done")

    pl = db.upsert_playlist(
        url="https://www.youtube.com/playlist?list=PL123",
        title="Python Basics",
        video_count=3,
    )
    items = [
        QueueItem(id=None, video_id="vid_done", url="u1", title="Intro", playlist_id=pl.id, playlist_index=1),
        QueueItem(id=None, video_id="vid_2", url="u2", title="Variables", playlist_id=pl.id, playlist_index=2),
        QueueItem(id=None, video_id="vid_3", url="u3", title="Loops", playlist_id=pl.id, playlist_index=3),
    ]
    added, skipped = db.add_queue_items(items, skip_archived_ids=archived_ids)
    assert added == 2
    assert skipped == 1

    listed = db.list_queue_items()
    assert [it.playlist_index for it in listed] == [1, 2, 3]
    assert listed[0].status == ItemStatus.COMPLETED.value
    assert listed[1].status == ItemStatus.WAITING.value

    next_item = db.get_next_pending_item()
    assert next_item is not None
    assert next_item.video_id == "vid_2"

    db.mark_item_completed(next_item, file_path=str(tmp_path / "002 - Variables.mp4"), file_size_bytes=1234)
    db.sync_archive_file(archive)
    assert "youtube vid_2" in archive.read_text(encoding="utf-8")

    stats = db.get_queue_stats()
    assert stats["total"] == 3
    assert stats["completed"] == 2
    assert stats["remaining"] == 1

    history = db.list_history(search="Variables", status="completed")
    assert len(history) == 1
    assert history[0].file_size_bytes == 1234
    db.close()


def test_crash_recovery_and_requeue_failed(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    db.add_queue_items(
        [
            QueueItem(id=None, video_id="v1", url="u1", title="One", playlist_index=1),
            QueueItem(id=None, video_id="v2", url="u2", title="Two", playlist_index=2),
        ]
    )
    items = db.list_queue_items()
    db.set_queue_item_status(items[0].id, ItemStatus.DOWNLOADING)
    db.mark_item_terminal_error(items[1], ItemStatus.FAILED, ErrorCategory.SERVER_503, "HTTP 503")

    recovered = db.reset_interrupted_downloads()
    assert recovered == 1
    assert db.get_queue_item(items[0].id).status == ItemStatus.WAITING.value

    requeued = db.requeue_failed_items()
    assert requeued == 1
    assert db.get_queue_item(items[1].id).status == ItemStatus.WAITING.value
    assert db.get_queue_item(items[1].id).retry_count == 0
    db.close()
