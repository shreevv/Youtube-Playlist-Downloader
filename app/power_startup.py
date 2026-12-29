"""Cross-platform power efficiency, startup registration & single-instance IPC."""

from __future__ import annotations

import hashlib
import logging
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from app.config import get_app_dir, get_data_dir, get_data_dir_override, is_frozen
from app.models import AppSettings
from app.platform_adapter import (
    APP_USER_MODEL_ID,
    RUN_KEY_PATH,
    RUN_VALUE_NAME,
    get_startup_adapter,
)

logger = logging.getLogger("yt_downloader.power")

__all__ = [
    "APP_USER_MODEL_ID",
    "RUN_KEY_PATH",
    "RUN_VALUE_NAME",
    "SingleInstanceGuard",
    "get_registered_startup_command",
    "get_startup_command",
    "has_resumable_work",
    "is_on_battery",
    "is_startup_registered",
    "set_background_process_priority",
    "set_startup_registered",
    "set_windows_app_id",
    "sync_startup_registration",
]


def set_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Set explicit AppUserModelID on Windows so Task Manager/Taskbar identify the app cleanly."""
    return get_startup_adapter().set_app_id(app_id)


def set_background_process_priority() -> bool:
    """Lower process priority so background downloads stay silent & battery-friendly."""
    return get_startup_adapter().set_background_priority()


def is_on_battery() -> bool | None:
    """Return True if running on battery, False if plugged in, None if unknown."""
    return get_startup_adapter().is_on_battery()


def get_startup_command(data_dir_override: Path | None = None) -> str:
    """Return the OS autostart command launching this app silently with --background."""
    override = data_dir_override if data_dir_override is not None else get_data_dir_override()

    if is_frozen():
        exe_path = Path(sys.executable).resolve()
        cmd = f'"{exe_path}" --background'
        if override is not None:
            cmd += f' --data-dir "{override.resolve()}"'
        return cmd

    # Prefer the branded EXE when built on Windows so Task Manager -> Startup apps shows
    # "YouTube Playlist Downloader" (not "Python") while keeping the same data folder.
    dist_exe = get_app_dir() / "dist" / "YouTubeDownloader.exe"
    if sys.platform.startswith("win") and dist_exe.is_file():
        data_dir = (override if override is not None else get_data_dir()).resolve()
        return f'"{dist_exe.resolve()}" --background --data-dir "{data_dir}"'

    py_exe = Path(sys.executable).resolve()
    pythonw = py_exe.with_name("pythonw.exe")
    runner = pythonw if (sys.platform.startswith("win") and pythonw.is_file()) else py_exe
    main_py = (get_app_dir() / "main.py").resolve()
    cmd = f'"{runner}" "{main_py}" --background'
    if override is not None:
        cmd += f' --data-dir "{override.resolve()}"'
    return cmd


def get_registered_startup_command() -> str | None:
    return get_startup_adapter().get_registered_command()


def is_startup_registered() -> bool:
    return bool(get_registered_startup_command())


def set_startup_registered(enabled: bool) -> bool:
    """Add or remove the per-user startup entry via the active platform adapter."""
    cmd = get_startup_command() if enabled else None
    return get_startup_adapter().set_registered_command(cmd)


def has_resumable_work(stats: dict[str, int]) -> bool:
    """Return True when paused, waiting, retrying, active, or retryable failed items exist."""
    return (
        int(stats.get("waiting", 0))
        + int(stats.get("downloading", 0))
        + int(stats.get("retrying", 0))
        + int(stats.get("paused", 0))
        + int(stats.get("failed", 0))
    ) > 0


def sync_startup_registration(
    settings: AppSettings, stats: dict[str, int] | None = None
) -> bool:
    """Keep the per-user startup entry registered whenever auto-resume is enabled.

    On Windows this keeps the app visible in Task Manager -> Startup apps while
    leaving StartupApproved\\Run untouched. On restart, --background exits
    immediately if no unfinished downloads remain.
    """
    _ = stats
    should_register = bool(settings.auto_resume_on_startup)
    current_cmd = get_registered_startup_command()
    if should_register:
        desired_cmd = get_startup_command()
        if current_cmd == desired_cmd:
            return True
        return set_startup_registered(True)
    if current_cmd is None:
        return True
    return set_startup_registered(False)


def _ipc_server_name() -> str:
    digest = hashlib.sha1(str(get_data_dir().resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return f"yt_playlist_dl_{digest}"


class SingleInstanceGuard(QObject):
    """Prevents duplicate background processes and wakes an existing instance on user launch."""

    show_requested = Signal()

    def __init__(self, server_name: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._name = server_name or _ipc_server_name()
        self._server: QLocalServer | None = None
        self._active_conns: list[QLocalSocket] = []

    def try_notify_existing(self, send_show: bool = True, timeout_ms: int = 500) -> bool:
        """Return True if another instance is already running (optionally asking it to show GUI)."""
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if not socket.waitForConnected(timeout_ms):
            return False
        if send_show:
            socket.write(b"SHOW\n")
            socket.flush()
            socket.waitForBytesWritten(timeout_ms)
        socket.waitForDisconnected(400)
        socket.disconnectFromServer()
        return True

    def start_listening(self) -> bool:
        QLocalServer.removeServer(self._name)
        server = QLocalServer(self)
        if not server.listen(self._name):
            logger.warning("SingleInstanceGuard listen failed: %s", server.errorString())
            return False
        server.newConnection.connect(self._on_new_connection)
        self._server = server
        return True

    def _on_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                continue
            self._active_conns.append(conn)
            conn.readyRead.connect(lambda c=conn: self._read_cmd(c))
            conn.disconnected.connect(lambda c=conn: self._cleanup_conn(c))
            if conn.bytesAvailable() > 0:
                self._read_cmd(conn)

    def _cleanup_conn(self, conn: QLocalSocket) -> None:
        self._read_cmd(conn)
        if conn in self._active_conns:
            self._active_conns.remove(conn)
        conn.deleteLater()

    def _read_cmd(self, conn: QLocalSocket) -> None:
        if conn.bytesAvailable() <= 0:
            return
        data = bytes(conn.readAll()).decode("utf-8", errors="ignore").strip().upper()
        if "SHOW" in data:
            self.show_requested.emit()
            conn.disconnectFromServer()

    def close(self) -> None:
        if self._server is not None:
            self._server.close()
            QLocalServer.removeServer(self._name)
            self._server = None
