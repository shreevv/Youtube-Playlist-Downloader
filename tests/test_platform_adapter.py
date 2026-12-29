"""Tests for cross-platform OS startup, priority, and battery adapters."""

from __future__ import annotations

from pathlib import Path

from app.platform_adapter import (
    LinuxStartupAdapter,
    MacOSStartupAdapter,
    WindowsStartupAdapter,
    get_startup_adapter,
)


def test_get_startup_adapter_selection() -> None:
    assert isinstance(get_startup_adapter("win32"), WindowsStartupAdapter)
    assert isinstance(get_startup_adapter("darwin"), MacOSStartupAdapter)
    assert isinstance(get_startup_adapter("linux"), LinuxStartupAdapter)


def test_linux_startup_adapter_desktop_roundtrip(tmp_path: Path) -> None:
    adapter = LinuxStartupAdapter(autostart_dir=tmp_path)
    assert adapter.get_registered_command() is None
    assert adapter.set_app_id() is False

    cmd = '"/opt/ytpd/YouTubeDownloader" --background'
    assert adapter.set_registered_command(cmd) is True
    assert adapter.get_registered_command() == cmd
    desktop_files = list(tmp_path.glob("*.desktop"))
    assert len(desktop_files) == 1
    assert "NoDisplay=true" in desktop_files[0].read_text(encoding="utf-8")

    assert adapter.set_registered_command(None) is True
    assert adapter.get_registered_command() is None


def test_macos_startup_adapter_plist_roundtrip(tmp_path: Path) -> None:
    adapter = MacOSStartupAdapter(agents_dir=tmp_path)
    assert adapter.get_registered_command() is None
    assert adapter.set_app_id() is False
    assert adapter.is_on_battery() is None

    cmd = '"/Applications/YouTube Playlist Downloader.app/Contents/MacOS/app" --background'
    assert adapter.set_registered_command(cmd) is True
    registered = adapter.get_registered_command()
    assert registered is not None and "--background" in registered
    assert len(list(tmp_path.glob("*.plist"))) == 1

    assert adapter.set_registered_command(None) is True
    assert adapter.get_registered_command() is None


def test_windows_startup_adapter_priority_and_battery_safe() -> None:
    adapter = WindowsStartupAdapter()
    # Safe to call on Windows (returns bool or None without raising)
    res = adapter.is_on_battery()
    assert res in (True, False, None)
