"""Tests for battery-efficient single-shot scheduling, silent boot auto-resume & single-instance IPC."""

from __future__ import annotations

import os
import time
from pathlib import Path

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
    import subprocess
    import sys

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
    helper_code = (
        "from PySide6.QtCore import QCoreApplication; "
        "from app.power_startup import SingleInstanceGuard; "
        "app = QCoreApplication([]); "
        f"ok = SingleInstanceGuard(server_name={name!r}).try_notify_existing(send_show=True, timeout_ms=2000); "
        "raise SystemExit(0 if ok else 1)"
    )
    proc = subprocess.Popen([sys.executable, "-c", helper_code])
    QTimer.singleShot(4000, loop.quit)
    loop.exec()
    rc = proc.wait(timeout=3.0)
    primary.close()
    assert rc == 0
    assert shown == [True]


def test_startup_entry_persists_when_enabled_for_task_manager(monkeypatch) -> None:
    """Task Manager -> Startup apps must keep the entry listed whenever the setting is enabled."""
    import app.power_startup as ps

    state: dict[str, object] = {"cmd": None, "calls": []}

    monkeypatch.setattr(ps, "get_registered_startup_command", lambda: state["cmd"])
    monkeypatch.setattr(ps, "get_startup_command", lambda: '"C:\\App\\YouTubeDownloader.exe" --background')

    def _fake_set(enabled: bool) -> bool:
        state["calls"].append(enabled)
        state["cmd"] = ps.get_startup_command() if enabled else None
        return True

    monkeypatch.setattr(ps, "set_startup_registered", _fake_set)

    empty_stats = {"waiting": 0, "downloading": 0, "retrying": 0, "paused": 0, "failed": 0, "completed": 5}
    assert ps.sync_startup_registration(AppSettings(auto_resume_on_startup=True), empty_stats) is True
    assert state["cmd"] == '"C:\\App\\YouTubeDownloader.exe" --background'
    assert state["calls"] == [True]

    # Same command already registered -> no redundant registry write.
    assert ps.sync_startup_registration(AppSettings(auto_resume_on_startup=True), empty_stats) is True
    assert state["calls"] == [True]

    # Stale pythonw command -> refreshed automatically to branded EXE command.
    state["cmd"] = '"C:\\Python\\pythonw.exe" "C:\\App\\main.py" --background'
    assert ps.sync_startup_registration(AppSettings(auto_resume_on_startup=True), empty_stats) is True
    assert state["cmd"] == '"C:\\App\\YouTubeDownloader.exe" --background'
    assert state["calls"] == [True, True]

    # Setting turned off -> removed cleanly.
    assert ps.sync_startup_registration(AppSettings(auto_resume_on_startup=False), empty_stats) is True
    assert state["cmd"] is None
    assert state["calls"] == [True, True, False]


def test_parse_cli_args_data_dir_and_version_info(tmp_path: Path) -> None:
    import app.power_startup as ps
    from app.config import get_data_dir, set_data_dir_override
    from app.main import parse_cli_args

    bg, dd, qt = parse_cli_args(["--background", "--data-dir", str(tmp_path), "-platform", "offscreen"])
    assert bg is True
    assert dd == str(tmp_path)
    assert qt == ["-platform", "offscreen"]

    bg2, dd2, qt2 = parse_cli_args([f"--data-dir={tmp_path}"])
    assert bg2 is False
    assert dd2 == str(tmp_path)
    assert qt2 == []

    prev = set_data_dir_override(tmp_path)
    try:
        assert get_data_dir() == tmp_path.resolve()
        cmd = ps.get_startup_command()
        assert "--background" in cmd
        assert f'--data-dir "{tmp_path.resolve()}"' in cmd
    finally:
        set_data_dir_override(None)
    assert prev == tmp_path.resolve()

    vi = Path(__file__).resolve().parent.parent / "packaging" / "version_info.txt"
    text = vi.read_text(encoding="utf-8")
    assert 'StringStruct("FileDescription", "YouTube Playlist Downloader")' in text
    assert 'StringStruct("ProductName", "YouTube Playlist Downloader")' in text
    assert 'StringStruct("CompanyName", "YouTube Playlist Downloader")' in text
