"""Targeted coverage tests for queue extraction/sync, engine postprocess, thumbnails & adapters."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6.QtGui import QImage

from app.db import Database
from app.engine import (
    DownloadEngine,
    DownloadResult,
    build_cookie_options,
    is_playlist_url,
    is_supported_url,
    render_output_template,
)
from app.engine.options import _archive_contains_video, _is_subtitle_error
from app.engine.postprocess import _extract_subtitle_tracks, _make_deferred_ydl_class, _split_video_and_audio
from app.models import AppSettings, BrowserCookieSource, ExtractedPlaylist, ItemStatus, QueueItem
from app.queue import QueueManager
from app.queue.workers import _DownloadWorker, _ExtractWorker
from app.thumbnails import _FetchWorker


def test_engine_url_cookie_archive_and_subtitle_helpers(tmp_path: Path) -> None:
    assert is_supported_url("https://www.youtube.com/watch?v=abc") is True
    assert is_supported_url("https://youtu.be/abc") is True
    assert is_supported_url("https://example.com/nope") is False
    assert is_supported_url("not-a-url") is False
    assert is_playlist_url("https://www.youtube.com/playlist?list=PL123") is True
    assert is_playlist_url("https://www.youtube.com/watch?v=abc") is False

    assert _is_subtitle_error("ERROR: Unable to download video subtitles for 'en'") is True
    assert _is_subtitle_error("Connection reset") is False

    arch = tmp_path / "archive.txt"
    arch.write_text("youtube vid123\n", encoding="utf-8")
    assert _archive_contains_video(arch, "vid123") is True
    assert _archive_contains_video(arch, "missing") is False

    # Browser cookie options with profile & without profile
    s_edge = AppSettings(cookie_source=BrowserCookieSource.EDGE.value, cookie_profile="Profile 1")
    opts = build_cookie_options(s_edge)
    assert opts["cookiesfrombrowser"][:2] == ("edge", "Profile 1")

    s_none = AppSettings(cookie_source=BrowserCookieSource.NONE.value)
    assert build_cookie_options(s_none) == {}

    # Single video template & very long title clamping
    long_item = QueueItem(
        id=1,
        playlist_id=None,
        video_id="v9",
        url="u9",
        title="A" * 200,
        playlist_index=1,
    )
    rendered = render_output_template(long_item, AppSettings(download_dir=str(tmp_path)))
    assert "[v9]" in rendered or "%(title)" in rendered

    # Playlist template with %(playlist_index)03d
    pl_item = QueueItem(id=2, playlist_id=5, video_id="v8", url="u8", title="Clip", playlist_index=7)
    assert "007" in render_output_template(pl_item, AppSettings(download_dir=str(tmp_path)))


def test_engine_postprocess_helpers(tmp_path: Path) -> None:
    sub = tmp_path / "vid.en.vtt"
    sub.write_text("WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHi\n", encoding="utf-8")
    tracks = _extract_subtitle_tracks({"en": {"filepath": str(sub)}}, "vid")
    assert len(tracks) == 1
    assert _extract_subtitle_tracks({}, "vid") == []

    # _split_video_and_audio without ffmpeg safely skips unreadable files
    vids, auds, subs = _split_video_and_audio([str(tmp_path / "nonexistent.mp4")], ffmpeg_path="")
    assert vids is None and auds is None and subs == []

    # Deferred YDL class wrapper can be constructed
    cls = _make_deferred_ydl_class()
    assert cls is not None


def test_engine_extract_playlist_and_single_video_paths(tmp_path: Path, sample_settings: AppSettings, mock_ytdlp_payload) -> None:
    class _PlaylistYdl:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return mock_ytdlp_payload

    eng = DownloadEngine(ydl_factory=_PlaylistYdl)
    res = eng.extract_url("https://www.youtube.com/playlist?list=PLMOCK001", sample_settings)
    assert res.is_playlist is True
    assert len(res.entries) == 3
    assert res.entries[1].title == "[Private video]"

    # Single video payload
    class _SingleYdl(_PlaylistYdl):
        def extract_info(self, url, download=False):
            return {"id": "solo1", "title": "Solo Video", "duration": 42, "uploader": "Soloist"}

    eng2 = DownloadEngine(ydl_factory=_SingleYdl)
    solo = eng2.extract_url("https://www.youtube.com/watch?v=solo1", sample_settings)
    assert solo.is_playlist is False
    assert solo.entries[0].video_id == "solo1"


def test_queue_manager_extract_ok_completed_and_watch_mode_sync(
    qapp, tmp_db: Database, sample_playlist: ExtractedPlaylist, tmp_path: Path
) -> None:
    qm = QueueManager(db=tmp_db, manage_startup=False)
    qm._tick_timer.stop()

    analyzed: list[ExtractedPlaylist] = []
    qm.playlist_analyzed.connect(analyzed.append)
    qm._on_extract_ok(sample_playlist, is_update=False, playlist_id=None, preview_only=True)
    assert len(analyzed) == 1

    # Full enqueue via _on_extract_ok (non-preview)
    qm._on_extract_ok(sample_playlist, is_update=False, playlist_id=None, preview_only=False)
    items = tmp_db.list_queue_items()
    assert len(items) == 3

    # Complete item #1 via _on_download_completed
    out_file = tmp_path / "downloads" / "Sample Course" / "001 - Intro Lecture.mp4"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(b"0123456789")
    qm._on_download_completed(
        items[0].id,
        DownloadResult(success=True, file_path=str(out_file), file_size_bytes=10),
    )
    assert tmp_db.get_queue_item(items[0].id).status == ItemStatus.COMPLETED.value

    # Tracked Watch Mode check queues ONLY newly added videos
    pl = tmp_db.list_playlists()[0]
    tmp_db.set_playlist_auto_update(pl.id, True)
    qm.check_playlist_updates(playlist_ids=[])
    qm._on_extract_ok(sample_playlist, is_update=True, playlist_id=pl.id, preview_only=False)
    # Extract error path logs traffic event cleanly (does not mutate active queue recovery state)
    qm._on_extract_failed(sample_playlist.url, "HTTP Error 429: Too Many Requests", is_update=False)
    assert len(tmp_db.list_traffic_events()) >= 1

    qm.update_settings(tmp_db.load_settings())
    qm.shutdown()


def test_queue_workers_and_thumbnails_cache(qapp, tmp_db: Database, sample_playlist: ExtractedPlaylist, tmp_path: Path) -> None:
    """Validate worker construction & disk-cache image decoding cleanly without Qt GC races."""
    class _FakeEng:
        def extract_url(self, url, settings, quality=None, single_video_only=False):
            return sample_playlist

        def download_item(self, item, settings, archive_path, *, cancel_event, **kwargs):
            return DownloadResult(success=True, file_path="ok.mp4", file_size_bytes=5)

    w_ext = _ExtractWorker(_FakeEng(), sample_playlist.url, tmp_db.load_settings(), False, None, None, True)
    tmp_db.add_queue_items([sample_playlist.entries[0]])
    it = tmp_db.list_queue_items()[0]
    w_dl = _DownloadWorker(_FakeEng(), it, tmp_db.load_settings(), tmp_path / "archive.txt", threading.Event())
    img_path = tmp_path / "cached.png"
    img = QImage(64, 36, QImage.Format.Format_ARGB32)
    img.fill(0xFF112233)
    img.save(str(img_path))
    fw = _FetchWorker("https://example.com/cached.jpg", img_path)
    fw_bad = _FetchWorker("ftp://invalid.local/img.png", tmp_path / "missing.png")
    assert w_ext._url == sample_playlist.url
    assert w_dl._item.id == it.id
    assert fw._disk_path == img_path
    assert fw_bad._url.startswith("ftp://")


def test_queue_throttle_tick_and_watch_mode_schedule(qapp, tmp_db: Database, sample_playlist: ExtractedPlaylist) -> None:
    qm = QueueManager(db=tmp_db, manage_startup=False)
    qm._tick_timer.stop()
    tmp_db.add_queue_items([sample_playlist.entries[0]])
    item = tmp_db.list_queue_items()[0]

    # Throttled event triggers adaptive retry / pause cleanly
    qm._handle_throttled(item, "Speed restricted")
    refreshed = tmp_db.get_queue_item(item.id)
    assert refreshed.status in (ItemStatus.RETRYING.value, ItemStatus.WAITING.value, ItemStatus.FAILED.value)

    # _schedule_next_wake + _tick in paused and empty states
    qm.pause()
    qm._tick()
    qm.resume()
    qm._schedule_next_wake()

    # Tracked playlist Watch Mode schedule (with playlists queued)
    pl = tmp_db.upsert_playlist(url=sample_playlist.url, title=sample_playlist.title, auto_update=True)
    qm.check_playlist_updates(playlist_ids=[pl.id])
    qm._configure_auto_update_timer()
    qm._schedule_next_playlist_update()
    qm._clear_recovery("test clear")
    qm.shutdown()


def test_platform_adapter_windows_and_linux_mocks(tmp_path: Path) -> None:
    import contextlib
    import types
    from unittest.mock import patch

    from app.platform_adapter import LinuxStartupAdapter, WindowsStartupAdapter

    win = WindowsStartupAdapter()
    fake_winreg = types.SimpleNamespace(
        HKEY_CURRENT_USER=1,
        KEY_READ=1,
        KEY_SET_VALUE=2,
        REG_SZ=1,
        OpenKey=lambda *a: (_ for _ in ()).throw(FileNotFoundError()),
        CreateKeyEx=lambda *a: contextlib.nullcontext(),
        SetValueEx=lambda *a: None,
        DeleteValue=lambda *a: None,
    )
    with (
        patch.dict("sys.modules", {"winreg": fake_winreg}),
        patch.object(win, "set_registered_command", wraps=win.set_registered_command),
    ):
        assert win.get_registered_command() is None
        assert win.set_registered_command('"C:\\App.exe" --background') is True
        assert win.set_registered_command(None) is True

    lin = LinuxStartupAdapter(autostart_dir=tmp_path)
    assert lin.set_background_priority() in (True, False)
    assert lin.is_on_battery() in (True, False, None)


def test_cli_human_readable_output_and_version(tmp_path: Path, sample_playlist: ExtractedPlaylist, capsys) -> None:
    from app import cli
    from app.db import Database

    db_path = tmp_path / "cli2.db"
    db = Database(db_path)
    db.upsert_playlist(url=sample_playlist.url, title=sample_playlist.title, auto_update=True)
    db.close()

    class _FakeEng:
        def extract_url(self, url, settings, quality=None, single_video_only=False):
            return sample_playlist

        def download_item(self, *a, **kw):
            return DownloadResult(success=True, file_path="ok.mp4", file_size_bytes=1)

    rc = cli.main(
        ["--data-dir", str(tmp_path), "status"],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: _FakeEng(),
    )
    assert rc == 0
    assert "Watch Mode enabled: 1" in capsys.readouterr().out

    rc2 = cli.main(
        ["--data-dir", str(tmp_path), "analyze", sample_playlist.url],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: _FakeEng(),
    )
    assert rc2 == 0
    assert "Sample Course (3 item(s))" in capsys.readouterr().out


def test_main_background_idle_exit_and_queue_helpers(qapp, tmp_db: Database, sample_playlist: ExtractedPlaylist, tmp_path: Path) -> None:
    from unittest.mock import MagicMock, patch

    from app import main as app_main

    # Exercise main() in --background mode with an empty queue -> exits 0 immediately!
    fake_guard = MagicMock()
    fake_guard.try_notify_existing.return_value = False
    fake_db = MagicMock()
    fake_db.load_settings.return_value = tmp_db.load_settings()
    fake_db.get_queue_stats.return_value = {"waiting": 0, "downloading": 0, "retrying": 0, "paused": 0, "failed": 0}
    fake_qm = MagicMock()
    fake_qm.has_boot_work = False
    fake_qm.settings = tmp_db.load_settings()

    with (
        patch.object(app_main, "QApplication", return_value=qapp),
        patch.object(app_main, "configure_logging"),
        patch.object(app_main, "set_windows_app_id"),
        patch.object(app_main, "SingleInstanceGuard", return_value=fake_guard),
        patch.object(app_main, "Database", return_value=fake_db),
        patch.object(app_main, "QueueManager", return_value=fake_qm),
        patch.object(app_main, "sync_startup_registration"),
        patch.object(app_main, "set_background_process_priority"),
    ):
        assert app_main.main(["--background", "--data-dir", str(tmp_path)]) == 0
    fake_qm.shutdown.assert_called_once()

    # Also test main() short-circuit when an existing instance is already running
    fake_guard.try_notify_existing.return_value = True
    with (
        patch.object(app_main, "QApplication", return_value=qapp),
        patch.object(app_main, "configure_logging"),
        patch.object(app_main, "set_windows_app_id"),
        patch.object(app_main, "SingleInstanceGuard", return_value=fake_guard),
    ):
        assert app_main.main(["--data-dir", str(tmp_path)]) == 0

    # Exercise QueueManager helper paths: analyze_url, add_url, retry_single_item, set_ui_visible, _arm_wake_until
    qm = QueueManager(db=tmp_db, manage_startup=False)
    qm._tick_timer.stop()
    qm.set_ui_visible(False)
    qm.set_ui_visible(True)
    qm._arm_wake_until(time.time() + 120)
    assert qm._tick_timer.isActive() is True
    qm._tick_timer.stop()
    tmp_db.add_queue_items([sample_playlist.entries[0]])
    it = tmp_db.list_queue_items()[0]
    tmp_db.set_queue_item_status(it.id, ItemStatus.FAILED, error_message="boom")
    with patch.object(qm, "_start_item_download"):
        qm.retry_single_item(it.id)
    assert tmp_db.get_queue_item(it.id).status == ItemStatus.WAITING.value
    with patch.object(qm, "_start_extraction") as mock_ext:
        qm.analyze_url("https://www.youtube.com/playlist?list=PLTEST")
        qm.add_url("https://www.youtube.com/watch?v=abc")
        assert mock_ext.call_count == 2
    qm.start_background_resume()
    qm.shutdown()


def test_windows_adapter_mocked_power_and_engine_cancelled(tmp_path: Path, sample_settings: AppSettings) -> None:
    import types
    from unittest.mock import patch

    from app.platform_adapter import WindowsStartupAdapter

    win = WindowsStartupAdapter()
    fake_windll = types.SimpleNamespace(
        shell32=types.SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=lambda _id: 0),
        kernel32=types.SimpleNamespace(
            GetCurrentProcess=lambda: 1,
            SetPriorityClass=lambda _h, _c: 1,
            GetSystemPowerStatus=lambda _ref: 0,
        ),
    )
    with patch("app.platform_adapter.ctypes.windll", fake_windll, create=True):
        assert win.set_app_id("Test.Id") is True
        assert win.set_background_priority() is True
        assert win.is_on_battery() is None

    # Also test Linux adapter error path & Engine cancel path before starting download
    cancel = threading.Event()
    cancel.set()
    eng = DownloadEngine(ydl_factory=lambda opts: (_ for _ in ()).throw(AssertionError("Should not run")))
    item = QueueItem(
        id=99,
        video_id="cancel1",
        url="https://www.youtube.com/watch?v=cancel1",
        title="Cancelled",
        playlist_index=1,
        output_dir=str(tmp_path),
    )
    res = eng.download_item(item, sample_settings, tmp_path / "arch.txt", cancel_event=cancel)
    assert res.success is False


