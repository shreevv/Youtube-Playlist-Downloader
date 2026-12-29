"""Thin modal dialog wrappers around shared workspace views (backward compatibility)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import QDialog, QDialogButtonBox, QVBoxLayout

from app.database import Database
from app.models import AppSettings
from app.ui.views import (
    HistoryView,
    PlaylistsView,
    RepairAndTrafficView,
    SettingsView,
)


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Settings — YouTube Playlist Downloader")
        self.resize(680, 560)
        layout = QVBoxLayout(self)
        self.view = SettingsView(settings, show_save_button=False, parent=self)
        layout.addWidget(self.view, stretch=1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_settings(self) -> AppSettings:
        return self.view.result_settings()


class HistoryDialog(QDialog):
    def __init__(self, db: Database, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Download History")
        self.resize(920, 540)
        layout = QVBoxLayout(self)
        self.view = HistoryView(db, parent=self)
        self.table = self.view.table
        layout.addWidget(self.view, stretch=1)


class PlaylistsDialog(QDialog):
    def __init__(self, db: Database, on_check_updates: Callable[[list[int]], None], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Tracked Playlists & Auto-Updates")
        self.resize(860, 460)
        layout = QVBoxLayout(self)
        self.view = PlaylistsView(db, on_check_updates=on_check_updates, parent=self)
        self.table = self.view.table
        layout.addWidget(self.view, stretch=1)


class TrafficLogDialog(QDialog):
    def __init__(self, db: Database, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Traffic & Recovery Events")
        self.resize(880, 460)
        layout = QVBoxLayout(self)
        self.view = RepairAndTrafficView(db, AppSettings(), Path("."), parent=self)
        self.view.tabs.setCurrentIndex(1)
        self.table = self.view.traffic_table
        layout.addWidget(self.view, stretch=1)


class RepairDialog(QDialog):
    def __init__(self, settings: AppSettings, default_folder: Path, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Repair & Merge Unmerged Downloads")
        self.resize(900, 500)
        layout = QVBoxLayout(self)
        self.view = RepairAndTrafficView(
            Database(":memory:"), settings, default_folder, parent=self
        )
        self.view.tabs.setCurrentIndex(0)
        layout.addWidget(self.view, stretch=1)

    def closeEvent(self, event) -> None:  # noqa: N802
        self.view.shutdown()
        super().closeEvent(event)
