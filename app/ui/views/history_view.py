"""Download History view — searchable SQLite records with CSV export."""

from __future__ import annotations

import csv

from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.db import Database
from app.traffic import format_bytes
from app.ui.icons import make_icon, make_icon_size
from app.ui.views.common import _open_path


class HistoryView(QWidget):
    """Embedded searchable SQLite download history panel."""

    def __init__(self, db: Database, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self._rows = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        filters = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search title, playlist, video ID, or error...")
        self.search_edit.textChanged.connect(self.reload)

        self.status_combo = QComboBox()
        self.status_combo.addItem("All statuses", "all")
        self.status_combo.addItem("Completed", "completed")
        self.status_combo.addItem("Failed", "failed")
        self.status_combo.addItem("Skipped", "skipped")
        self.status_combo.currentIndexChanged.connect(self.reload)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setIcon(make_icon("refresh", "#94A3B8", 14))
        refresh_btn.setIconSize(make_icon_size(14))
        refresh_btn.clicked.connect(self.reload)

        filters.addWidget(self.search_edit, stretch=1)
        filters.addWidget(self.status_combo)
        filters.addWidget(refresh_btn)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["DATE", "TITLE", "PLAYLIST", "QUALITY", "STATUS", "SIZE", "DETAILS"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 148)
        self.table.setColumnWidth(2, 200)
        self.table.setColumnWidth(3, 84)
        self.table.setColumnWidth(4, 96)
        self.table.setColumnWidth(5, 92)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, stretch=1)

        bottom = QHBoxLayout()
        self.count_label = QLabel("")
        self.count_label.setObjectName("mutedText")
        open_btn = QPushButton("Open folder")
        open_btn.setIcon(make_icon("folder", "#CBD5E1", 14))
        open_btn.setIconSize(make_icon_size(14))
        open_btn.clicked.connect(self._open_selected_folder)
        export_btn = QPushButton("Export CSV")
        export_btn.clicked.connect(self._export_csv)
        clear_btn = QPushButton("Clear history")
        clear_btn.setObjectName("ghostButton")
        clear_btn.clicked.connect(self._clear_history)

        bottom.addWidget(self.count_label)
        bottom.addStretch(1)
        bottom.addWidget(open_btn)
        bottom.addWidget(export_btn)
        bottom.addWidget(clear_btn)
        layout.addLayout(bottom)

        self.reload()

    def reload(self) -> None:
        self._rows = self.db.list_history(
            search=self.search_edit.text(),
            status=str(self.status_combo.currentData() or "all"),
            limit=500,
        )
        self.table.setRowCount(len(self._rows))
        for r, entry in enumerate(self._rows):
            self.table.setItem(r, 0, QTableWidgetItem(entry.downloaded_at.replace("T", " ")[:19]))
            self.table.setItem(r, 1, QTableWidgetItem(entry.title))
            self.table.setItem(r, 2, QTableWidgetItem(entry.playlist_title or "Single"))
            self.table.setItem(r, 3, QTableWidgetItem(entry.quality.upper()))
            self.table.setItem(r, 4, QTableWidgetItem(entry.status.title()))
            self.table.setItem(r, 5, QTableWidgetItem(format_bytes(entry.file_size_bytes) if entry.file_size_bytes else "-"))
            self.table.setItem(r, 6, QTableWidgetItem(entry.error_message or entry.file_path))
        self.count_label.setText(f"{len(self._rows)} history record(s)")

    def _open_selected_folder(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._rows):
            _open_path(self._rows[row].file_path)

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export History CSV", "download_history.csv", "CSV (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["Date", "Video ID", "Title", "Playlist", "Quality", "Status", "Size Bytes", "File Path", "Error"])
            for e in self._rows:
                writer.writerow([
                    e.downloaded_at, e.video_id, e.title, e.playlist_title,
                    e.quality, e.status, e.file_size_bytes, e.file_path, e.error_message,
                ])
        QMessageBox.information(self, "Export Complete", f"Exported {len(self._rows)} record(s) to:\n{path}")

    def _clear_history(self) -> None:
        if QMessageBox.question(
            self,
            "Clear History",
            "Delete all download history records? (Archive IDs and downloaded files are kept.)",
        ) == QMessageBox.StandardButton.Yes:
            self.db.clear_history()
            self.reload()
