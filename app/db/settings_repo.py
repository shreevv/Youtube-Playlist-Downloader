"""Settings repository backed by the SQLite key/value table."""

from __future__ import annotations

import json
from dataclasses import asdict

from app.config import get_default_archive_path, get_default_download_dir
from app.db.connection import DatabaseConnection
from app.models import AppSettings


class SettingsRepository:
    """Loads and persists normalized AppSettings records."""

    def __init__(self, conn: DatabaseConnection) -> None:
        self._db = conn

    @property
    def _conn(self):
        return self._db._conn

    @property
    def _lock(self):
        return self._db._lock

    def load_settings(self) -> AppSettings:
        defaults = AppSettings(
            download_dir=str(get_default_download_dir()),
            archive_file=str(get_default_archive_path()),
        )
        data = asdict(defaults)
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM settings").fetchall()
        for row in rows:
            key = row["key"]
            if key in data:
                try:
                    data[key] = json.loads(row["value"])
                except (ValueError, TypeError):
                    data[key] = row["value"]
        settings = AppSettings(**data)
        if not settings.download_dir:
            settings.download_dir = str(get_default_download_dir())
        if not settings.archive_file:
            settings.archive_file = str(get_default_archive_path())
        return settings.normalized()

    def save_settings(self, settings: AppSettings) -> None:
        normalized = settings.normalized()
        payload = asdict(normalized)
        with self._lock:
            self._conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(k, json.dumps(v)) for k, v in payload.items()],
            )
            self._conn.commit()
