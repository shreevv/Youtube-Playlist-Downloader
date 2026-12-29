"""SQLite persistence package composed of focused repositories."""

from app.db.connection import DatabaseConnection
from app.db.database import Database
from app.db.history_repo import HistoryRepository
from app.db.playlist_repo import PlaylistRepository
from app.db.queue_repo import QueueRepository
from app.db.settings_repo import SettingsRepository

__all__ = [
    "Database",
    "DatabaseConnection",
    "HistoryRepository",
    "PlaylistRepository",
    "QueueRepository",
    "SettingsRepository",
]
