"""Focused workspace views package (Settings, History, Playlists, Repair)."""

from app.ui.views.history_view import HistoryView
from app.ui.views.playlists_view import PlaylistsView
from app.ui.views.repair_view import RepairAndTrafficView
from app.ui.views.settings_view import SettingsView

__all__ = ["HistoryView", "PlaylistsView", "RepairAndTrafficView", "SettingsView"]
