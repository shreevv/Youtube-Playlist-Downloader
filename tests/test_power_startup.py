"""Tests for battery-efficient single-shot scheduling, silent boot auto-resume & single-instance IPC."""

from __future__ import annotations

import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.database import Database
from app.downloader import DownloadProgress, DownloadResult
from app.models import AppSettings, ItemStatus, QueueItem
from app.power_startup import (
    SingleInstanceGuard,
    get_startup_command,
    has_resumable_work,
)
from app.queue_manager import QueueManager


def _ensure_qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_has_resumable_work_and_startup_command() -> None:
    assert has_resumable_work({"waiting": 0, "downloading": 0, "retrying": 0, "paused": 0, "failed": 0, "completed": 5, "skipped": 1}) is False
    assert has_resumable_work({"waiting": 1, "downloading": 0, "retrying": 0, "paused": 0, "failed": 0}) is True
    assert has_resumable_work({"waiting": 0, "downloading": 0, "retrying": 0, "paused": 1, "failed": 0}) is True
    assert has_resumable_work({"waiting": 0, "downloading": 0, "retrying": 0, "paused": 0, "failed": 2}) is True
    cmd = get_startup_command()
    assert "--background" in cmd


def test_zero_idle_wakeups_and_exact_background_sleep(tmp_path: Path) -> None:
    _ensure_qapp()
    db = Database(tmp_path / "bat.db")
    db.save_settings(
        AppSettings(
            download_dir=str(tmp_path),
            archive_file=str(tmp_path / "archive.txt"),
            rate_limit_pause_seconds=180,
            progress_save_interval_seconds=10,
        )
    )
    qm = QueueManager(db=db, manage_startup=False)
    # Idle queue -> ZERO running polling timer!
    assert qm._tick_timer.isSingleShot() is True
    assert qm._tick_timer.isActive() is False

    db.add_queue_items([QueueItem(id=None, video_id="v1", url="u1", title="Long", playlist_index=1)])
    items = db.list_queue_items()

    # Hidden/background mode suppresses UI progress signals and throttles SQLite writes to 10s.
    qm.set_ui_visible(False)
    emitted: list[float] = []
    qm.item_progress.connect(lambda _id, pct, _spd, _eta: emitted.append(pct))
    qm._on_download_progress(items[0].id, DownloadProgress(percent=10.0, status="downloading"))
    qm._on_download_progress(items[0].id, DownloadProgress(percent=12.0, status="downloading"))
    assert emitted == []  # zero UI repaint signals when hidden!
    assert db.get_queue_item(items[0].id).progress_percent == 10.0  # second write throttled!

    # HTTP 429 cooldown in background sleeps ONCE until exact deadline (~180s) instead of waking 180 times!
    qm._handle_download_error(
        items[0],
        DownloadResult(success=False, error_message="ERROR: HTTP Error 429: Too Many Requests"),
    )
    assert qm._tick_timer.isActive() is True
    assert qm._tick_timer.interval() > 100_000, f"Expected single exact sleep, got {qm._tick_timer.interval()}ms"
    qm.shutdown()
    db.close()


def test_silent_boot_auto_resume_and_exit_when_done_or_blocked(tmp_path: Path) -> None:
    _ensure_qapp()
    # 1. Empty / completed-only DB -> has_boot_work is False (exits immediately!).
    db_done = Database(tmp_path / "done.db")
    db_done.save_settings(AppSettings(download_dir=str(tmp_path), archive_file=str(tmp_path / "a.txt")))
    db_done.add_queue_items([QueueItem(id=None, video_id="c1", url="u1", title="Done", playlist_index=1)])
    it = db_done.list_queue_items()[0]
    db_done.mark_item_completed(it, file_path="done.mp4")
    qm_done = QueueManager(db=db_done, auto_resume_on_boot=True, manage_startup=False)
    assert qm_done.has_boot_work is False
    qm_done.shutdown()
    db_done.close()

    # 2. Paused + Failed + Permanently Skipped DB -> boot auto-resumes paused & failed, keeps skipped!
    db = Database(tmp_path / "boot.db")
    db.save_settings(AppSettings(download_dir=str(tmp_path), archive_file=str(tmp_path / "b.txt")))
    db.add_queue_items(
        [
            QueueItem(id=None, video_id="p1", url="u1", title="Paused", playlist_index=1),
            QueueItem(id=None, video_id="f1", url="u2", title="Failed", playlist_index=2),
            QueueItem(id=None, video_id="s1", url="u3", title="Skipped", playlist_index=3),
        ]
    )
    rows = db.list_queue_items()
    db.set_queue_item_status(rows[0].id, ItemStatus.PAUSED)
    db.set_queue_item_status(rows[1].id, ItemStatus.FAILED)
    db.set_queue_item_status(rows[2].id, ItemStatus.SKIPPED)

    qm = QueueManager(db=db, auto_resume_on_boot=True, manage_startup=False)
    assert qm.has_boot_work is True
    assert db.get_queue_item(rows[0].id).status == ItemStatus.WAITING.value
    assert db.get_queue_item(rows[1].id).status == ItemStatus.WAITING.value
    assert db.get_queue_item(rows[2].id).status == ItemStatus.SKIPPED.value

    # Non-recoverable blocker in silent background mode emits background_idle so process closes cleanly!
    idle_fired = []
    qm.background_idle.connect(lambda: idle_fired.append(True))
    qm._handle_download_error(
        rows[0],
        DownloadResult(success=False, error_message="Sign in to confirm you're not a bot"),
    )
    assert idle_fired == [True]
    qm.shutdown()
    db.close()


def test_single_instance_guard_wakes_running_instance() -> None:
    import threading
    from PySide6.QtCore import QEventLoop, QTimer

    _ensure_qapp()
    name = f"yt_test_ipc_{int(time.time() * 1000)}"
    primary = SingleInstanceGuard(server_name=name)
    assert primary.start_listening() is True
    shown: list[bool] = []
    loop = QEventLoop()

    def _on_show() -> None:
        shown.append(True)
        loop.quit()

    primary.show_requested.connect(_on_show)
    notified: list[bool] = []

    def _second_process() -> None:
        secondary = SingleInstanceGuard(server_name=name)
        notified.append(secondary.try_notify_existing(send_show=True, timeout_ms=1000))

    t = threading.Thread(target=_second_process, daemon=True)
    QTimer.singleShot(2500, loop.quit)
    QTimer.singleShot(20, t.start)
    loop.exec()
    t.join(timeout=2.0)
    assert notified == [True]
    assert shown == [True]
    primary.close()
