"""Repair Unmerged & Traffic Events workspace view."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.db import Database
from app.engine import find_ffmpeg
from app.models import AppSettings
from app.recovery import UnmergedGroup, discover_unmerged_groups, repair_unmerged_group
from app.traffic import format_bytes, format_duration
from app.ui.icons import make_icon, make_icon_size


class _RepairScanWorker(QThread):
    finished_scan = Signal(list)

    def __init__(self, folder: Path, ffmpeg_path: str | None) -> None:
        super().__init__()
        self._folder = folder
        self._ffmpeg_path = ffmpeg_path

    def run(self) -> None:
        groups = discover_unmerged_groups(
            self._folder, ffmpeg_path=self._ffmpeg_path, recursive=True
        )
        self.finished_scan.emit(groups)


class _RepairMergeWorker(QThread):
    progress = Signal(int, float, str)
    item_done = Signal(int, bool, str)
    all_done = Signal(int, int)

    def __init__(
        self,
        groups: list[tuple[int, UnmergedGroup]],
        settings: AppSettings,
        ffmpeg_path: str,
    ) -> None:
        super().__init__()
        self._groups = groups
        self._settings = settings
        self._ffmpeg_path = ffmpeg_path
        self.cancel_event = threading.Event()

    def run(self) -> None:
        fixed = 0
        failed = 0
        for row_idx, group in self._groups:
            if self.cancel_event.is_set():
                break

            def _cb(pct: float, stage: str, cur_s: float, tot_s: float, r=row_idx) -> None:
                detail = (
                    f"{stage} · {int(round(pct))}% ({format_duration(cur_s)} / {format_duration(tot_s)})"
                    if tot_s > 0
                    else stage
                )
                self.progress.emit(r, pct, detail)

            mres = repair_unmerged_group(
                group,
                ffmpeg_path=self._ffmpeg_path,
                target_container=self._settings.merge_output_format or "mp4",
                fallback_to_mkv=self._settings.fallback_to_mkv_on_merge_error,
                faststart_max_mb=self._settings.faststart_max_mb,
                min_timeout_minutes=self._settings.merge_timeout_minutes,
                keep_subtitle_files=self._settings.keep_subtitle_files,
                cancel_event=self.cancel_event,
                on_progress=_cb,
            )
            if mres.success:
                fixed += 1
                info = f"Saved {Path(mres.output_path).name}"
                if mres.embedded_subtitle_count:
                    info += f" ({mres.embedded_subtitle_count} sub)"
                if mres.used_fallback_container:
                    info += f" [{mres.container.upper()} fallback]"
                self.item_done.emit(row_idx, True, info)
            else:
                failed += 1
                self.item_done.emit(row_idx, False, mres.error_message)
        self.all_done.emit(fixed, failed)


class RepairAndTrafficView(QWidget):
    """Combined Repair Unmerged Files & Traffic Events screen."""

    def __init__(self, db: Database, settings: AppSettings, default_folder: Path, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.settings = settings
        self._groups: list[UnmergedGroup] = []
        self._scan_worker: _RepairScanWorker | None = None
        self._merge_worker: _RepairMergeWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        tabs = QTabWidget()
        layout.addWidget(tabs, stretch=1)

        # ---- Tab 1: Repair Unmerged ----
        rep = QWidget()
        rl = QVBoxLayout(rep)
        rl.setContentsMargins(6, 8, 6, 6)
        rl.setSpacing(10)

        intro = QLabel(
            "Scan any download folder for leftover yt-dlp stream files (.fXXX + subtitles) from interrupted "
            "or stuck-at-99% downloads and merge them safely without re-downloading. Incomplete .part files are preserved."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedText")
        rl.addWidget(intro)

        folder_row = QHBoxLayout()
        self.folder_edit = QLineEdit(str(default_folder))
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self._browse)
        self.scan_btn = QPushButton("Scan folder")
        self.scan_btn.setIcon(make_icon("analyze", "#CBD5E1", 14))
        self.scan_btn.setIconSize(make_icon_size(14))
        self.scan_btn.clicked.connect(self._start_scan)
        folder_row.addWidget(self.folder_edit, stretch=1)
        folder_row.addWidget(browse_btn)
        folder_row.addWidget(self.scan_btn)
        rl.addLayout(folder_row)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["TITLE / STEM", "VIDEO", "AUDIO", "SUBTITLES", "SIZE", "STATUS"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        rl.addWidget(self.table, stretch=1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)
        rl.addWidget(self.progress_bar)

        self.status_label = QLabel("Ready to scan.")
        self.status_label.setObjectName("mutedText")
        rl.addWidget(self.status_label)

        rb = QHBoxLayout()
        self.merge_btn = QPushButton("Merge ready pairs")
        self.merge_btn.setObjectName("primaryButton")
        self.merge_btn.setEnabled(False)
        self.merge_btn.clicked.connect(self._start_merge)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_merge)
        rb.addWidget(self.merge_btn)
        rb.addWidget(self.cancel_btn)
        rb.addStretch(1)
        rl.addLayout(rb)

        tabs.addTab(rep, "Repair unmerged")

        # ---- Tab 2: Traffic & Recovery Log ----
        tr = QWidget()
        tl = QVBoxLayout(tr)
        tl.setContentsMargins(6, 8, 6, 6)
        tl.setSpacing(10)

        self.traffic_table = QTableWidget(0, 5)
        self.traffic_table.setHorizontalHeaderLabels(["TIMESTAMP", "LEVEL", "CATEGORY", "MESSAGE", "ACTION TAKEN"])
        self.traffic_table.setAlternatingRowColors(True)
        self.traffic_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.traffic_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.traffic_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.traffic_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.traffic_table.verticalHeader().setVisible(False)
        tl.addWidget(self.traffic_table, stretch=1)

        tb = QHBoxLayout()
        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.reload_traffic)
        clr_btn = QPushButton("Clear log")
        clr_btn.setObjectName("ghostButton")
        clr_btn.clicked.connect(self._clear_traffic)
        tb.addWidget(ref_btn)
        tb.addWidget(clr_btn)
        tb.addStretch(1)
        tl.addLayout(tb)

        tabs.addTab(tr, "Traffic && recovery log")
        self.tabs = tabs
        self.reload_traffic()

    def set_settings(self, settings: AppSettings) -> None:
        self.settings = settings

    def reload_traffic(self) -> None:
        events = self.db.list_traffic_events(limit=300)
        self.traffic_table.setRowCount(len(events))
        for r, ev in enumerate(events):
            self.traffic_table.setItem(r, 0, QTableWidgetItem(ev.timestamp.replace("T", " ")[:19]))
            self.traffic_table.setItem(r, 1, QTableWidgetItem(ev.level.upper()))
            self.traffic_table.setItem(r, 2, QTableWidgetItem(ev.category))
            self.traffic_table.setItem(r, 3, QTableWidgetItem(ev.message))
            self.traffic_table.setItem(r, 4, QTableWidgetItem(ev.action_taken))

    def _clear_traffic(self) -> None:
        self.db.clear_traffic_events()
        self.reload_traffic()

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Scan", self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)

    def _start_scan(self) -> None:
        folder = Path(self.folder_edit.text().strip()).expanduser()
        if not folder.exists():
            QMessageBox.warning(self, "Folder Not Found", f"Directory does not exist:\n{folder}")
            return
        ff = find_ffmpeg(self.settings.ffmpeg_path)
        self.scan_btn.setEnabled(False)
        self.merge_btn.setEnabled(False)
        self.status_label.setText("Scanning folder for leftover unmerged files...")
        self._scan_worker = _RepairScanWorker(folder, ff.path if ff else None)
        self._scan_worker.finished_scan.connect(self._on_scan_done)
        self._scan_worker.start()

    def _on_scan_done(self, groups: list[UnmergedGroup]) -> None:
        self.scan_btn.setEnabled(True)
        self._groups = groups
        self.table.setRowCount(len(groups))
        ready_count = 0
        for r, g in enumerate(groups):
            self.table.setItem(r, 0, QTableWidgetItem(g.stem))
            self.table.setItem(r, 1, QTableWidgetItem(str(len(g.video_files))))
            self.table.setItem(r, 2, QTableWidgetItem(str(len(g.audio_files))))
            self.table.setItem(r, 3, QTableWidgetItem(str(len(g.subtitle_files))))
            self.table.setItem(r, 4, QTableWidgetItem(format_bytes(g.total_bytes)))
            if g.is_complete_pair or g.has_only_video_plus_subs:
                ready_count += 1
                st = "Ready to merge"
            elif g.partial_files:
                st = f"Incomplete ({len(g.partial_files)} .part — resume download)"
            else:
                st = "Missing companion stream"
            self.table.setItem(r, 5, QTableWidgetItem(st))
        self.merge_btn.setEnabled(ready_count > 0)
        self.status_label.setText(
            f"Found {len(groups)} leftover group(s) · {ready_count} ready to merge."
            if groups
            else "No unmerged leftover stream files found."
        )

    def _start_merge(self) -> None:
        ff = find_ffmpeg(self.settings.ffmpeg_path)
        if not ff:
            QMessageBox.warning(self, "FFmpeg Missing", "Install or configure FFmpeg in Settings first.")
            return
        targets = [
            (idx, g)
            for idx, g in enumerate(self._groups)
            if g.is_complete_pair or g.has_only_video_plus_subs
        ]
        if not targets:
            return
        self.merge_btn.setEnabled(False)
        self.scan_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._merge_worker = _RepairMergeWorker(targets, self.settings, ff.path)
        self._merge_worker.progress.connect(self._on_merge_progress)
        self._merge_worker.item_done.connect(self._on_merge_item_done)
        self._merge_worker.all_done.connect(self._on_merge_all_done)
        self._merge_worker.start()

    def _on_merge_progress(self, row_idx: int, pct: float, detail: str) -> None:
        self.progress_bar.setValue(int(round(max(0.0, min(100.0, pct)))))
        self.status_label.setText(detail)
        if 0 <= row_idx < self.table.rowCount():
            self.table.setItem(row_idx, 5, QTableWidgetItem(detail))

    def _on_merge_item_done(self, row_idx: int, ok: bool, detail: str) -> None:
        if 0 <= row_idx < self.table.rowCount():
            self.table.setItem(row_idx, 5, QTableWidgetItem(("Saved · " if ok else "Failed · ") + detail))

    def _on_merge_all_done(self, fixed: int, failed: int) -> None:
        self.scan_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress_bar.setValue(100 if fixed > 0 and failed == 0 else 0)
        self.status_label.setText(f"Repair finished: {fixed} merged, {failed} failed.")

    def _cancel_merge(self) -> None:
        if self._merge_worker:
            self._merge_worker.cancel_event.set()
            self.status_label.setText("Cancelling merge (source stream files preserved)...")

    def shutdown(self) -> None:
        if self._merge_worker and self._merge_worker.isRunning():
            self._merge_worker.cancel_event.set()
            self._merge_worker.wait(3000)
        if self._scan_worker and self._scan_worker.isRunning():
            self._scan_worker.wait(1500)
