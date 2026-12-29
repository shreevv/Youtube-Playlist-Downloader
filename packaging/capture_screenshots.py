"""Capture genuine screenshots of the running PySide6 app into docs/screenshots/."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from app.database import Database
from app.downloader import DownloadResult
from app.models import AppSettings, ExtractedPlaylist, ItemStatus, QueueItem
from app.queue_manager import QueueManager
from app.ui.main_window import (
    PAGE_ANALYZE,
    PAGE_DASHBOARD,
    PAGE_HISTORY,
    PAGE_QUEUE,
    PAGE_SETTINGS,
    MainWindow,
)
from app.ui.theme import DARK_STYLESHEET

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"


def _load_fonts() -> None:
    for fp in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\seguisb.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if Path(fp).exists():
            QFontDatabase.addApplicationFont(fp)


def _demo_thumb(color_a: str, color_b: str, label: str) -> QPixmap:
    pm = QPixmap(320, 180)
    p = QPainter(pm)
    grad = QLinearGradient(0, 0, 320, 180)
    grad.setColorAt(0.0, QColor(color_a))
    grad.setColorAt(1.0, QColor(color_b))
    p.fillRect(0, 0, 320, 180, grad)
    p.setPen(QColor(255, 255, 255, 200))
    p.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
    p.drawText(pm.rect(), 0x0084, label)  # AlignCenter
    p.end()
    return pm


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    _load_fonts()
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(DARK_STYLESHEET)

    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        db = Database(td_p / "demo.db")
        db.save_settings(
            AppSettings(
                download_dir=str(td_p / "Downloads"),
                archive_file=str(td_p / "archive.txt"),
                quality="1080p",
                embed_subtitles=True,
                subtitle_languages="en",
                stream_buffer_mb=16,
            )
        )
        pl = db.upsert_playlist(
            url="https://www.youtube.com/playlist?list=PLPY101",
            title="Complete Python Programming Course",
            uploader="Code Academy",
            video_count=4,
        )
        items_seed = [
            QueueItem(id=None, video_id="v1", url="https://youtu.be/v1", title="Introduction to Python", playlist_id=pl.id, playlist_title=pl.title, uploader="Code Academy", playlist_index=1, duration_seconds=740, thumbnail_url="demo://1"),
            QueueItem(id=None, video_id="v2", url="https://youtu.be/v2", title="Python Variables & Types", playlist_id=pl.id, playlist_title=pl.title, uploader="Code Academy", playlist_index=2, duration_seconds=1085, thumbnail_url="demo://2"),
            QueueItem(id=None, video_id="v3", url="https://youtu.be/v3", title="Loops & Control Flow", playlist_id=pl.id, playlist_title=pl.title, uploader="Code Academy", playlist_index=3, duration_seconds=1420, thumbnail_url="demo://3"),
            QueueItem(id=None, video_id="v4", url="https://youtu.be/v4", title="Building a CLI Tool", playlist_id=pl.id, playlist_title=pl.title, uploader="Code Academy", playlist_index=4, duration_seconds=2150, thumbnail_url="demo://4"),
        ]
        db.add_queue_items(items_seed)
        rows = db.list_queue_items()
        db.mark_item_completed(rows[0], file_path=str(td_p / "001 - Introduction to Python.mp4"), file_size_bytes=124_500_000, note="1 subtitle(s) embedded")
        db.set_queue_item_status(rows[1].id, ItemStatus.DOWNLOADING)

        qm = QueueManager(db=db)
        qm._tick_timer.stop()
        qm._user_paused = False
        win = MainWindow(queue_manager=qm, load_thumbnails=False)
        win.show()
        app.processEvents()

        thumbs = {
            "demo://cover": _demo_thumb("#1E293B", "#881337", "PYTHON 101"),
            "demo://1": _demo_thumb("#0F172A", "#065F46", "01 · INTRO"),
            "demo://2": _demo_thumb("#0F172A", "#1E3A8A", "02 · TYPES"),
            "demo://3": _demo_thumb("#0F172A", "#78350F", "03 · LOOPS"),
            "demo://4": _demo_thumb("#0F172A", "#4C1D95", "04 · CLI"),
        }

        # 1. Main Dashboard
        win.switch_page(PAGE_DASHBOARD)
        win._on_item_stage(rows[1].id, 62.0, 12.4 * 1024 * 1024, 48, "Downloading video stream")
        win._on_status_changed("Downloading", "#002 · Python Variables & Types · 62% · 12.4 MB/s")
        for u, pm in thumbs.items():
            win._on_thumbnail_ready(u, pm)
        app.processEvents()
        win.grab().save(str(OUT / "01_dashboard.png"))

        # 2. Playlist Analysis
        extracted = ExtractedPlaylist(
            url="https://www.youtube.com/playlist?list=PLPY101",
            is_playlist=True,
            title="Complete Python Programming Course",
            uploader="Code Academy",
            thumbnail_url="demo://cover",
            total_duration_seconds=5395,
            entries=[
                QueueItem(id=None, video_id="v1", url="https://youtu.be/v1", title="Introduction to Python", uploader="Code Academy", playlist_index=1, duration_seconds=740, thumbnail_url="demo://1"),
                QueueItem(id=None, video_id="v2", url="https://youtu.be/v2", title="Python Variables & Types", uploader="Code Academy", playlist_index=2, duration_seconds=1085, thumbnail_url="demo://2"),
                QueueItem(id=None, video_id="v3", url="https://youtu.be/v3", title="Loops & Control Flow", uploader="Code Academy", playlist_index=3, duration_seconds=1420, thumbnail_url="demo://3"),
                QueueItem(id=None, video_id="v4", url="https://youtu.be/v4", title="Building a CLI Tool", uploader="Code Academy", playlist_index=4, duration_seconds=2150, thumbnail_url="demo://4"),
            ],
        )
        win.analyze_url_edit.setText(extracted.url)
        win.switch_page(PAGE_ANALYZE)
        win._on_playlist_analyzed(extracted)
        for u, pm in thumbs.items():
            win._on_thumbnail_ready(u, pm)
        app.processEvents()
        win.grab().save(str(OUT / "02_playlist_analysis.png"))

        # 3. Video Selection (one deselected + filter applied visual)
        win._selectable_rows[2].checkbox.setChecked(False)
        win._update_selection_count()
        app.processEvents()
        win.grab().save(str(OUT / "03_video_selection.png"))

        # 4. Active Download Queue (with Merging live progress + Smart Recovery banner)
        win.switch_page(PAGE_QUEUE)
        win._on_item_stage(rows[1].id, 64.0, 0.0, 0, "Merging + embedding 1 subtitle(s) (MP4) · 64% (11:34 / 18:05)")
        win._on_status_changed("Merging", "Merging + embedding 1 subtitle(s) (MP4) · 64%")
        qm._handle_download_error(rows[2], DownloadResult(success=False, error_message="ERROR: HTTP Error 429: Too Many Requests"))
        app.processEvents()
        win.grab().save(str(OUT / "04_active_queue.png"))

        # 5. Download Completion
        qm._clear_recovery("Done")
        for idx, r in enumerate(rows[1:], start=2):
            db.mark_item_completed(r, file_path=str(td_p / f"{idx:03d} - {r.title}.mp4"), file_size_bytes=185_000_000 + idx * 10_000_000, note="1 subtitle(s) embedded")
        win.refresh_queue()
        win._on_status_changed("Completed", "All 4 video(s) completed.")
        for u, pm in thumbs.items():
            win._on_thumbnail_ready(u, pm)
        app.processEvents()
        win.grab().save(str(OUT / "05_completion.png"))

        # 6. Download History
        win.switch_page(PAGE_HISTORY)
        app.processEvents()
        win.grab().save(str(OUT / "06_history.png"))

        # 7. Settings (Subtitles & Performance tab)
        win.switch_page(PAGE_SETTINGS)
        from PySide6.QtWidgets import QTabWidget

        tab_w = win.settings_view.findChild(QTabWidget)
        if tab_w is not None:
            tab_w.setCurrentIndex(1)
        app.processEvents()
        win.grab().save(str(OUT / "07_settings.png"))

        win.close()
        db.close()

    print("Captured 7 screenshots into", OUT)


if __name__ == "__main__":
    main()
