"""Traffic-safe, strictly sequential thumbnail loader with LRU + disk cache.

Fetches thumbnails one at a time with a 6-second timeout and keeps an in-memory
LRU cache so large playlists stay responsive without bursting image requests.
"""

from __future__ import annotations

from collections import OrderedDict, deque
import hashlib
import logging
from pathlib import Path
import threading
from typing import Optional
from urllib.request import Request, urlopen

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPixmap

from app.config import get_data_dir

logger = logging.getLogger("yt_downloader.thumbnails")

_CACHE_LIMIT = 160
_FETCH_TIMEOUT_S = 6.0
_MAX_BYTES = 2 * 1024 * 1024  # 2 MB cap per thumbnail


def rounded_pixmap(pixmap: QPixmap, width: int, height: int, radius: int = 8) -> QPixmap:
    """Scale-crop a pixmap cleanly to (width, height) with rounded corners."""
    if pixmap.isNull():
        return pixmap
    scaled = pixmap.scaled(
        width,
        height,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    x = max(0, (scaled.width() - width) // 2)
    y = max(0, (scaled.height() - height) // 2)
    cropped = scaled.copy(x, y, width, height)

    out = QPixmap(width, height)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, width, height, radius, radius)
    painter.setClipPath(path)
    painter.drawPixmap(0, 0, cropped)
    painter.end()
    return out


def make_placeholder_thumbnail(width: int = 128, height: int = 72, radius: int = 8) -> QPixmap:
    """Generate a subtle, clean dark placeholder pixmap for missing thumbnails."""
    pm = QPixmap(width, height)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0.5, 0.5, width - 1, height - 1, radius, radius)
    painter.fillPath(path, QColor("#181D27"))
    painter.setPen(QColor("#2A3140"))
    painter.drawPath(path)

    # Subtle play triangle mark centered
    cx, cy = width / 2.0, height / 2.0
    tri = QPainterPath()
    tri.moveTo(cx - 6, cy - 8)
    tri.lineTo(cx + 9, cy)
    tri.lineTo(cx - 6, cy + 8)
    tri.closeSubpath()
    painter.fillPath(tri, QColor("#3A4458"))
    painter.end()
    return pm


class _FetchWorker(QThread):
    fetched = Signal(str, bytes)  # url, raw_bytes (empty on failure)

    def __init__(self, url: str, disk_path: Path) -> None:
        super().__init__()
        self._url = url
        self._disk_path = disk_path
        self.cancelled = False

    def run(self) -> None:
        if self.cancelled:
            return
        if self._disk_path.is_file() and self._disk_path.stat().st_size > 0:
            try:
                self.fetched.emit(self._url, self._disk_path.read_bytes())
                return
            except OSError:
                pass
        if not (self._url.startswith("http://") or self._url.startswith("https://")):
            self.fetched.emit(self._url, b"")
            return
        try:
            req = Request(self._url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(req, timeout=_FETCH_TIMEOUT_S) as resp:
                data = resp.read(_MAX_BYTES)
            if data and not self.cancelled:
                try:
                    self._disk_path.parent.mkdir(parents=True, exist_ok=True)
                    self._disk_path.write_bytes(data)
                except OSError:
                    pass
                self.fetched.emit(self._url, data)
                return
        except Exception as exc:
            logger.debug("Thumbnail fetch failed (%s): %s", self._url, exc)
        self.fetched.emit(self._url, b"")


class ThumbnailLoader(QObject):
    """Strictly sequential (1 request at a time) async thumbnail loader with LRU cache."""

    thumbnail_ready = Signal(str, QPixmap)

    def __init__(self, parent: Optional[QObject] = None, enabled: bool = True) -> None:
        super().__init__(parent)
        self.enabled = enabled
        self._cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._failed: set[str] = set()
        self._pending: deque[str] = deque()
        self._queued_set: set[str] = set()
        self._active_worker: Optional[_FetchWorker] = None
        self._cache_dir = get_data_dir() / "cache" / "thumbnails"
        self._shutdown = False

    def get_cached(self, url: str) -> Optional[QPixmap]:
        if not url:
            return None
        pm = self._cache.get(url)
        if pm is not None:
            self._cache.move_to_end(url)
        return pm

    def request(self, url: str) -> Optional[QPixmap]:
        """Return cached pixmap immediately, or enqueue a single sequential fetch."""
        cleaned = (url or "").strip()
        if not cleaned or not self.enabled or self._shutdown:
            return None
        cached = self.get_cached(cleaned)
        if cached is not None:
            return cached
        if cleaned in self._failed or cleaned in self._queued_set:
            return None
        self._pending.append(cleaned)
        self._queued_set.add(cleaned)
        self._pump()
        return None

    def _disk_path_for(self, url: str) -> Path:
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return self._cache_dir / f"{digest}.img"

    def _pump(self) -> None:
        if self._shutdown or self._active_worker is not None or not self._pending:
            return
        url = self._pending.popleft()
        worker = _FetchWorker(url, self._disk_path_for(url))
        worker.fetched.connect(self._on_fetched)
        worker.finished.connect(self._on_worker_finished)
        self._active_worker = worker
        worker.start()

    def _on_fetched(self, url: str, raw: bytes) -> None:
        self._queued_set.discard(url)
        if not raw:
            self._failed.add(url)
            return
        pm = QPixmap()
        if pm.loadFromData(raw):
            self._cache[url] = pm
            self._cache.move_to_end(url)
            while len(self._cache) > _CACHE_LIMIT:
                self._cache.popitem(last=False)
            self.thumbnail_ready.emit(url, pm)
        else:
            self._failed.add(url)

    def _on_worker_finished(self) -> None:
        worker = self._active_worker
        self._active_worker = None
        if worker is not None:
            worker.deleteLater()
        self._pump()

    def shutdown(self) -> None:
        self._shutdown = True
        self._pending.clear()
        self._queued_set.clear()
        if self._active_worker is not None:
            self._active_worker.cancelled = True
            self._active_worker.wait(1500)
