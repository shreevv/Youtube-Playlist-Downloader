"""Offscreen PySide6 QA tests covering Obsidian Precision shell, analysis, selection, dialogs & states."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.database import Database
from app.downloader import DownloadResult
from app.models import AppSettings, ExtractedPlaylist, ItemStatus, QueueItem
from app.queue_manager import QueueManager
from app.ui.dialogs import (
    HistoryDialog,
    PlaylistsDialog,
    RepairDialog,
    SettingsDialog,
    TrafficLogDialog,
)
from app.ui.main_window import (
    PAGE_ANALYZE,
    PAGE_DASHBOARD,
    PAGE_HISTORY,
    PAGE_PLAYLISTS,
    PAGE_QUEUE,
    PAGE_REPAIR,
    PAGE_SETTINGS,
    MainWindow,
)
from app.ui.theme import DARK_STYLESHEET


def test_main_window_and_dialogs_render(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_STYLESHEET)

    db = Database(tmp_path / "gui.db")
    db.save_settings(AppSettings(download_dir=str(tmp_path), archive_file=str(tmp_path / "archive.txt")))
    pl = db.upsert_playlist(
        url="https://www.youtube.com/playlist?list=PLDEMO",
        title="Python Masterclass",
        video_count=3,
    )
    db.add_queue_items(
        [
            QueueItem(id=None, video_id="v1", url="u1", title="Introduction to Python", playlist_id=pl.id, playlist_index=1, duration_seconds=425),
            QueueItem(id=None, video_id="v2", url="u2", title="Python Variables", playlist_id=pl.id, playlist_index=2, duration_seconds=610),
            QueueItem(id=None, video_id="v3", url="u3", title="Python Loops", playlist_id=pl.id, playlist_index=3, duration_seconds=540),
        ]
    )
    items = db.list_queue_items()
    db.mark_item_completed(items[0], file_path=str(tmp_path / "001 - Introduction.mp4"), file_size_bytes=55_000_000)
    db.set_queue_item_status(items[1].id, ItemStatus.DOWNLOADING)

    qm = QueueManager(db=db)
    qm._tick_timer.stop()
    window = MainWindow(queue_manager=qm, load_thumbnails=False)
    window.show()
    app.processEvents()

    # Verify sidebar navigation across every page cleanly
    for page in (PAGE_DASHBOARD, PAGE_ANALYZE, PAGE_QUEUE, PAGE_HISTORY, PAGE_PLAYLISTS, PAGE_REPAIR, PAGE_SETTINGS):
        window.switch_page(page)
        app.processEvents()

    window.switch_page(PAGE_QUEUE)
    window._on_item_stage(items[1].id, 62.0, 4.2 * 1024 * 1024, 34, "Downloading video stream")
    assert "3 videos · 1 completed · 2 remaining" in window.queue_summary_label.text()
    assert not window.recovery_banner.isVisible()

    # Trigger Smart Recovery banner and verify visibility + text
    qm._handle_download_error(
        items[1],
        DownloadResult(success=False, error_message="ERROR: HTTP Error 429: Too Many Requests"),
    )
    app.processEvents()
    assert window.recovery_banner.isVisible()
    assert "HTTP 429" in window.recovery_banner.title_label.text()
    assert "Auto-resume" in window.recovery_banner.countdown_label.text()

    # Verify every dialog wrapper constructs cleanly
    settings_dlg = SettingsDialog(qm.settings, parent=window)
    res_s = settings_dlg.result_settings()
    assert res_s.quality == qm.settings.quality
    assert res_s.embed_subtitles is True
    assert res_s.subtitle_languages == "en"
    assert res_s.fallback_to_mkv_on_merge_error is True
    assert res_s.stream_buffer_mb == 16
    settings_dlg.close()

    repair_dlg = RepairDialog(qm.settings, default_folder=tmp_path, parent=window)
    repair_dlg.close()

    history_dlg = HistoryDialog(db, parent=window)
    assert history_dlg.table.rowCount() == 1
    history_dlg.close()

    playlists_dlg = PlaylistsDialog(db, on_check_updates=lambda _ids: None, parent=window)
    assert playlists_dlg.table.rowCount() == 1
    playlists_dlg.close()

    traffic_dlg = TrafficLogDialog(db, parent=window)
    assert traffic_dlg.table.rowCount() >= 1
    traffic_dlg.close()

    window.close()
    db.close()


def test_playlist_analysis_selection_and_ordering(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    db = Database(tmp_path / "sel.db")
    db.save_settings(AppSettings(download_dir=str(tmp_path), archive_file=str(tmp_path / "archive.txt")))
    qm = QueueManager(db=db)
    qm._tick_timer.stop()
    window = MainWindow(queue_manager=qm, load_thumbnails=False)
    window.show()

    extracted = ExtractedPlaylist(
        url="https://www.youtube.com/playlist?list=PLSEL",
        is_playlist=True,
        title="Data Structures Course",
        uploader="CS Studio",
        total_duration_seconds=3600,
        entries=[
            QueueItem(id=None, video_id="a1", url="https://youtu.be/a1", title="Arrays", playlist_index=1, duration_seconds=600),
            QueueItem(id=None, video_id="a2", url="https://youtu.be/a2", title="Linked Lists", playlist_index=2, duration_seconds=900),
            QueueItem(id=None, video_id="a3", url="https://youtu.be/a3", title="Binary Trees", playlist_index=3, duration_seconds=1200),
            QueueItem(id=None, video_id="a4", url="https://youtu.be/a4", title="[Private video]", playlist_index=4, status=ItemStatus.SKIPPED.value),
        ],
    )
    window.switch_page(PAGE_ANALYZE)
    window._on_playlist_analyzed(extracted)
    app.processEvents()

    assert window.hero_card.isVisible()
    assert "Data Structures Course" in window.hero_title_lbl.text()
    assert len(window._selectable_rows) == 4
    # Private/skipped row starts unchecked & disabled
    assert not window._selectable_rows[3].checkbox.isChecked()
    assert not window._selectable_rows[3].checkbox.isEnabled()

    # Deselect item 2 ("Linked Lists") and filter test
    window._selectable_rows[1].checkbox.setChecked(False)
    window._filter_selectable_rows("Trees")
    assert window._selectable_rows[2].isVisible()
    assert not window._selectable_rows[0].isVisible()
    window._filter_selectable_rows("")

    added, _ = qm.enqueue_selected(extracted, selected_indices=[1, 3], quality="1080p", start_immediately=False)
    assert added == 2
    queued = db.list_queue_items()
    assert [it.playlist_index for it in queued] == [1, 3]
    assert [it.title for it in queued] == ["Arrays", "Binary Trees"]

    # Re-queueing same indices prevents duplicates
    added2, skipped2 = qm.enqueue_selected(extracted, selected_indices=[1, 3], quality="1080p", start_immediately=False)
    assert added2 == 0
    assert skipped2 == 2

    # Error card state
    window._on_analysis_failed("https://youtu.be/bad", "Invalid URL")
    assert window.analyze_error_card.isVisible()

    window.close()
    db.close()


def test_sqlite_migration_adds_thumbnail_column_and_large_playlist(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    # Simulate an older schema without thumbnail_url columns.
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE playlists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT NOT NULL UNIQUE, title TEXT NOT NULL, uploader TEXT NOT NULL DEFAULT '',
            quality TEXT NOT NULL DEFAULT '1080p', output_dir TEXT NOT NULL DEFAULT '',
            video_count INTEGER NOT NULL DEFAULT 0, completed_count INTEGER NOT NULL DEFAULT 0,
            auto_update INTEGER NOT NULL DEFAULT 0, last_checked_at TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE queue_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            playlist_id INTEGER, playlist_title TEXT NOT NULL DEFAULT '',
            video_id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL,
            uploader TEXT NOT NULL DEFAULT '', playlist_index INTEGER NOT NULL DEFAULT 1,
            duration_seconds INTEGER, quality TEXT NOT NULL DEFAULT '1080p',
            output_dir TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'waiting',
            progress_percent REAL NOT NULL DEFAULT 0.0, speed_bps REAL NOT NULL DEFAULT 0.0,
            eta_seconds INTEGER, downloaded_bytes INTEGER NOT NULL DEFAULT 0,
            total_bytes INTEGER NOT NULL DEFAULT 0, file_path TEXT NOT NULL DEFAULT '',
            retry_count INTEGER NOT NULL DEFAULT 0, max_retries INTEGER NOT NULL DEFAULT 4,
            next_retry_at REAL, error_category TEXT NOT NULL DEFAULT 'none',
            error_message TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, completed_at TEXT NOT NULL DEFAULT ''
        );
        """
    )
    conn.commit()
    conn.close()

    db = Database(db_path)
    pl = db.upsert_playlist(url="https://youtube.com/playlist?list=PLBIG", title="Big Playlist", thumbnail_url="https://i.ytimg.com/vi/x/mqdefault.jpg", video_count=60)
    assert pl.thumbnail_url.startswith("https://")
    many = [
        QueueItem(id=None, video_id=f"vid_{i}", url=f"https://youtu.be/vid_{i}", title=f"Lesson {i}", playlist_id=pl.id, playlist_index=i, duration_seconds=300)
        for i in range(1, 61)
    ]
    added, _ = db.add_queue_items(many)
    assert added == 60
    assert len(db.list_queue_items()) == 60
    db.close()
