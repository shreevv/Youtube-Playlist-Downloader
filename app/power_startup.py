"""Windows power efficiency, per-user startup registration & single-instance IPC.

Zero external dependencies (stdlib winreg/ctypes + QtNetwork QLocalServer).
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
from pathlib import Path
import sys
from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from app.config import get_app_dir, get_data_dir, get_data_dir_override, is_frozen
from app.models import AppSettings

logger = logging.getLogger("yt_downloader.power")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "YouTubePlaylistDownloader"
APP_USER_MODEL_ID = "YouTubePlaylistDownloader.Desktop.1"
_BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def set_windows_app_id(app_id: str = APP_USER_MODEL_ID) -> bool:
    """Set explicit AppUserModelID so Windows Task Manager/Taskbar identify the app cleanly."""
    if os.name != "nt":
        return False
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        return True
    except Exception as exc:
        logger.debug("Could not set AppUserModelID: %s", exc)
        return False


def set_background_process_priority() -> bool:
    """Lower process priority on Windows so background downloads stay silent & battery-friendly."""
    if os.name != "nt":
        return False
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetCurrentProcess()
        return bool(kernel32.SetPriorityClass(handle, _BELOW_NORMAL_PRIORITY_CLASS))
    except Exception as exc:
        logger.debug("Could not lower process priority: %s", exc)
        return False


def is_on_battery() -> Optional[bool]:
    """Return True if running on battery, False if plugged in, None if unknown."""
    if os.name != "nt":
        return None
    try:
        class _SYSTEM_POWER_STATUS(ctypes.Structure):
            _fields_ = [
                ("ACLineStatus", ctypes.c_ubyte),
                ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong),
                ("BatteryFullLifeTime", ctypes.c_ulong),
            ]

        status = _SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            if status.ACLineStatus == 0:
                return True
            if status.ACLineStatus == 1:
                return False
    except Exception:
        pass
    return None


def get_startup_command(data_dir_override: Optional[Path] = None) -> str:
    """Return the exact Windows Run command launching this app silently with --background."""
    override = data_dir_override if data_dir_override is not None else get_data_dir_override()

    if is_frozen():
        exe_path = Path(sys.executable).resolve()
        cmd = f'"{exe_path}" --background'
        if override is not None:
            cmd += f' --data-dir "{override.resolve()}"'
        return cmd

    # Prefer the branded EXE when built so Task Manager -> Startup apps shows
    # "YouTube Playlist Downloader" (not "Python") while keeping the same data folder.
    dist_exe = get_app_dir() / "dist" / "YouTubeDownloader.exe"
    if dist_exe.is_file():
        data_dir = (override if override is not None else get_data_dir()).resolve()
        return f'"{dist_exe.resolve()}" --background --data-dir "{data_dir}"'

    # Fall back to pythonw.exe when running from source without a built EXE.
    py_exe = Path(sys.executable).resolve()
    pythonw = py_exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.is_file() else py_exe
    main_py = (get_app_dir() / "main.py").resolve()
    cmd = f'"{runner}" "{main_py}" --background'
    if override is not None:
        cmd += f' --data-dir "{override.resolve()}"'
    return cmd


def get_registered_startup_command() -> Optional[str]:
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return str(val) if val else None
    except FileNotFoundError:
        return None
    except OSError:
        return None


def is_startup_registered() -> bool:
    return bool(get_registered_startup_command())


def set_startup_registered(enabled: bool) -> bool:
    """Add or remove the per-user HKCU Run entry (requires zero admin permissions)."""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                cmd = get_startup_command()
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, cmd)
                logger.info("Registered Windows silent auto-resume startup entry.")
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE_NAME)
                    logger.info("Removed Windows startup entry (no unfinished downloads).")
                except FileNotFoundError:
                    pass
        return True
    except OSError as exc:
        logger.warning("Could not update Windows startup entry: %s", exc)
        return False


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
    settings: AppSettings, stats: Optional[dict[str, int]] = None
) -> bool:
    """Keep HKCU Run entry registered whenever auto-resume is enabled.

    This guarantees the app remains visible in Windows Task Manager -> Startup apps.
    When Windows restarts with no unfinished downloads, --background exits immediately
    instead of staying resident. Existing Task Manager disable state in
    StartupApproved\\Run is never modified.
    """
    _ = stats  # kept for backward-compatible callers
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

    def __init__(self, server_name: Optional[str] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._name = server_name or _ipc_server_name()
        self._server: Optional[QLocalServer] = None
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
        # Wait briefly for Windows named pipe delivery before closing.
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
