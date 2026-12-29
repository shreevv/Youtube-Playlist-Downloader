"""Cross-platform OS startup, power-priority, and battery adapters.

Isolates Windows registry/ctypes calls behind a clean Protocol so the same
codebase runs cleanly on Windows (HKCU Run), Linux (XDG autostart .desktop),
and macOS (LaunchAgents plist).
"""

from __future__ import annotations

import ctypes
import logging
import os
import plistlib
import sys
from pathlib import Path
from typing import Protocol

logger = logging.getLogger("yt_downloader.platform")

APP_ID = "com.shreevv.youtubeplaylistdownloader"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "YouTubePlaylistDownloader"
APP_USER_MODEL_ID = "YouTubePlaylistDownloader.Desktop.1"
_BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


class StartupAdapter(Protocol):
    """OS-specific adapter for process priority, battery status, and auto-start."""

    def set_background_priority(self) -> bool: ...
    def set_app_id(self, app_id: str = APP_USER_MODEL_ID) -> bool: ...
    def is_on_battery(self) -> bool | None: ...
    def get_registered_command(self) -> str | None: ...
    def set_registered_command(self, command: str | None) -> bool: ...


class WindowsStartupAdapter:
    """Windows implementation using kernel32, shell32, and per-user HKCU Run."""

    def set_background_priority(self) -> bool:
        try:
            kernel32 = ctypes.windll.kernel32
            return bool(kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), _BELOW_NORMAL_PRIORITY_CLASS))
        except Exception as exc:
            logger.debug("Could not lower Windows process priority: %s", exc)
            return False

    def set_app_id(self, app_id: str = APP_USER_MODEL_ID) -> bool:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
            return True
        except Exception as exc:
            logger.debug("Could not set AppUserModelID: %s", exc)
            return False

    def is_on_battery(self) -> bool | None:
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

    def get_registered_command(self) -> str | None:
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, RUN_VALUE_NAME)
                return str(val) if val else None
        except (FileNotFoundError, OSError):
            return None

    def set_registered_command(self, command: str | None) -> bool:
        try:
            import winreg

            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                if command:
                    winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, command)
                    logger.info("Registered Windows silent auto-resume startup entry.")
                else:
                    try:
                        winreg.DeleteValue(key, RUN_VALUE_NAME)
                        logger.info("Removed Windows startup entry.")
                    except FileNotFoundError:
                        pass
            return True
        except OSError as exc:
            logger.warning("Could not update Windows startup entry: %s", exc)
            return False


class LinuxStartupAdapter:
    """Linux implementation using XDG autostart .desktop entries and nice(5)."""

    def __init__(self, autostart_dir: Path | None = None) -> None:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
        self._desktop_file = (autostart_dir or (base / "autostart")) / f"{APP_ID}.desktop"

    def set_background_priority(self) -> bool:
        if not hasattr(os, "nice"):
            return False
        try:
            os.nice(5)
            return True
        except OSError:
            return False

    def set_app_id(self, app_id: str = APP_USER_MODEL_ID) -> bool:
        return False

    def is_on_battery(self) -> bool | None:
        power_dir = Path("/sys/class/power_supply")
        if not power_dir.is_dir():
            return None
        for supply in power_dir.iterdir():
            online = supply / "online"
            kind = supply / "type"
            if kind.is_file() and online.is_file():
                if kind.read_text(encoding="utf-8", errors="ignore").strip().lower() == "mains":
                    val = online.read_text(encoding="utf-8", errors="ignore").strip()
                    if val == "0":
                        return True
                    if val == "1":
                        return False
        return None

    def get_registered_command(self) -> str | None:
        if not self._desktop_file.is_file():
            return None
        for line in self._desktop_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("Exec="):
                return line[5:].strip()
        return None

    def set_registered_command(self, command: str | None) -> bool:
        try:
            if not command:
                self._desktop_file.unlink(missing_ok=True)
                return True
            self._desktop_file.parent.mkdir(parents=True, exist_ok=True)
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=YouTube Playlist Downloader\n"
                f"Exec={command}\n"
                "Hidden=false\n"
                "NoDisplay=true\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
            self._desktop_file.write_text(content, encoding="utf-8")
            return True
        except OSError as exc:
            logger.warning("Could not update Linux autostart entry: %s", exc)
            return False


class MacOSStartupAdapter:
    """macOS implementation using per-user LaunchAgents plist and nice(5)."""

    def __init__(self, agents_dir: Path | None = None) -> None:
        self._plist_file = (agents_dir or (Path.home() / "Library" / "LaunchAgents")) / f"{APP_ID}.plist"

    def set_background_priority(self) -> bool:
        if not hasattr(os, "nice"):
            return False
        try:
            os.nice(5)
            return True
        except OSError:
            return False

    def set_app_id(self, app_id: str = APP_USER_MODEL_ID) -> bool:
        return False

    def is_on_battery(self) -> bool | None:
        return None

    def get_registered_command(self) -> str | None:
        if not self._plist_file.is_file():
            return None
        try:
            data = plistlib.loads(self._plist_file.read_bytes())
            args = data.get("ProgramArguments") or []
            return " ".join(str(a) for a in args) if args else None
        except Exception:
            return None

    def set_registered_command(self, command: str | None) -> bool:
        import shlex

        try:
            if not command:
                self._plist_file.unlink(missing_ok=True)
                return True
            self._plist_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "Label": APP_ID,
                "ProgramArguments": shlex.split(command),
                "RunAtLoad": True,
                "ProcessType": "Background",
            }
            self._plist_file.write_bytes(plistlib.dumps(payload))
            return True
        except OSError as exc:
            logger.warning("Could not update macOS LaunchAgent: %s", exc)
            return False


def get_startup_adapter(platform_name: str | None = None) -> StartupAdapter:
    """Return the StartupAdapter matching the current (or supplied) OS platform."""
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win"):
        return WindowsStartupAdapter()
    if plat == "darwin":
        return MacOSStartupAdapter()
    return LinuxStartupAdapter()
