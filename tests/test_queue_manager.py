"""Tests for QueueManager Smart Recovery, HTTP 429 auto-pause, retries, and skips."""

from __future__ import annotations

import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.database import Database
from app.downloader import DownloadResult
from app.models import AppSettings, ErrorCategory, ItemStatus, QueueItem
from app.queue_manager import QueueManager


def _ensure_qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_http_429_triggers_smart_recovery_banner_and_preserves_queue(tmp_path: Path) -> None:
    _ensure_qapp()
    db = Database(tmp_path / "q.db")
    db.save_settings(
        AppSettings(
            download_dir=str(tmp_path),
            archive_file=str(tmp_path / "archive.txt"),
            rate_limit_pause_seconds=120,
            rate_limit_max_auto_resumes=3,
            auto_resume_on_429=True,
        )
    )
    db.add_queue_items(
        [
            QueueItem(id=None, video_id="v1", url="u1", title="Video 1", playlist_index=1),
            QueueItem(id=None, video_id="v2", url="u2", title="Video 2", playlist_index=2),
        ]
    )
    qm = QueueManager(db=db)
    qm._tick_timer.stop()

    items = db.list_queue_items()
    qm._handle_download_error(
        items[0],
        DownloadResult(success=False, error_message="ERROR: HTTP Error 429: Too Many Requests"),
    )

    assert qm.recovery_state.active is True
    assert qm.recovery_state.category == ErrorCategory.RATE_LIMIT_429.value
    assert qm.recovery_state.auto_resume_enabled is True
    assert qm.recovery_state.remaining_count == 2
    assert db.get_queue_item(items[0].id).status == ItemStatus.WAITING.value

    events = db.list_traffic_events()
    assert len(events) == 1
    assert events[0].category == ErrorCategory.RATE_LIMIT_429.value

    # Simulate cooldown expiry -> auto-resumes!
    qm._recovery_pause_until = time.time() - 1
    qm._next_start_at = None
    qm._user_paused = True  # avoid launching real yt-dlp in unit test
    qm._clear_recovery("Test resume")
    assert qm.recovery_state.active is False
    qm.shutdown()
    db.close()


def test_bot_check_unavailable_and_403_retry_handling(tmp_path: Path) -> None:
    _ensure_qapp()
    db = Database(tmp_path / "q2.db")
    db.save_settings(
        AppSettings(
            download_dir=str(tmp_path),
            archive_file=str(tmp_path / "archive.txt"),
            max_retries=2,
            base_retry_delay_seconds=10,
            delay_min_seconds=0,
            delay_max_seconds=0,
        )
    )
    db.add_queue_items(
        [
            QueueItem(id=None, video_id="v1", url="u1", title="Unavailable Vid", playlist_index=1, max_retries=2),
            QueueItem(id=None, video_id="v2", url="u2", title="Forbidden Vid", playlist_index=2, max_retries=2),
            QueueItem(id=None, video_id="v3", url="u3", title="Bot Vid", playlist_index=3, max_retries=2),
        ]
    )
    qm = QueueManager(db=db)
    qm._tick_timer.stop()
    items = db.list_queue_items()

    # 1. Unavailable -> immediately skipped
    qm._handle_download_error(items[0], DownloadResult(success=False, error_message="ERROR: Video unavailable"))
    assert db.get_queue_item(items[0].id).status == ItemStatus.SKIPPED.value

    # 2. HTTP 403 -> scheduled retrying + adaptive session enabled
    qm._handle_download_error(items[1], DownloadResult(success=False, error_message="HTTP Error 403: Forbidden"))
    updated_v2 = db.get_queue_item(items[1].id)
    assert updated_v2.status == ItemStatus.RETRYING.value
    assert updated_v2.retry_count == 1
    assert items[1].id in qm._adaptive_items

    # 3. Bot verification -> queue paused awaiting browser cookies
    qm._handle_download_error(
        items[2],
        DownloadResult(success=False, error_message="Sign in to confirm you're not a bot"),
    )
    assert qm.is_paused is True
    assert qm.recovery_state.active is True
    assert qm.recovery_state.category == ErrorCategory.BOT_CHECK.value
    assert qm.recovery_state.auto_resume_enabled is False

    qm.shutdown()
    db.close()
