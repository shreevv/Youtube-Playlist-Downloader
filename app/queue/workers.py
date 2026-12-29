"""QThread worker adapters for sequential metadata extraction and video downloads."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from app.engine import DownloadEngine
from app.models import AppSettings, QueueItem


class _ExtractWorker(QThread):
    finished_ok = Signal(object, bool, object, bool)  # ExtractedPlaylist, is_update, playlist_id, preview_only
    failed = Signal(str, str, bool)  # url, error_msg, is_update

    def __init__(
        self,
        engine: DownloadEngine,
        url: str,
        settings: AppSettings,
        quality: str,
        single_video_only: bool = False,
        is_update: bool = False,
        playlist_id: int | None = None,
        preview_only: bool = False,
    ) -> None:
        super().__init__()
        self._engine = engine
        self._url = url
        self._settings = settings
        self._quality = quality
        self._single_video_only = single_video_only
        self._is_update = is_update
        self._playlist_id = playlist_id
        self._preview_only = preview_only

    def run(self) -> None:
        try:
            extracted = self._engine.extract_url(
                url=self._url,
                settings=self._settings,
                quality=self._quality,
                single_video_only=self._single_video_only,
            )
            self.finished_ok.emit(extracted, self._is_update, self._playlist_id, self._preview_only)
        except Exception as exc:
            self.failed.emit(self._url, str(exc), self._is_update)


class _DownloadWorker(QThread):
    progress = Signal(int, object)  # item_id, DownloadProgress
    log_line = Signal(str, str)  # level, message
    completed = Signal(int, object)  # item_id, DownloadResult

    def __init__(
        self,
        engine: DownloadEngine,
        item: QueueItem,
        settings: AppSettings,
        archive_path: Path,
        adaptive_mode: bool = False,
    ) -> None:
        super().__init__()
        self._engine = engine
        self._item = item
        self._settings = settings
        self._archive_path = archive_path
        self._adaptive_mode = adaptive_mode
        self.cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        assert self._item.id is not None
        result = self._engine.download_item(
            item=self._item,
            settings=self._settings,
            archive_path=self._archive_path,
            cancel_event=self.cancel_event,
            adaptive_mode=self._adaptive_mode,
            on_progress=lambda p: self.progress.emit(self._item.id, p),
            on_log=lambda lvl, msg: self.log_line.emit(lvl, msg),
        )
        self.completed.emit(self._item.id, result)
