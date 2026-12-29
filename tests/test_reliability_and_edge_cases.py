"""Comprehensive failure-mode, concurrency, config, recovery & thumbnail tests."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QImage

from app.config import (
    configure_logging,
    get_default_archive_path,
    get_default_download_dir,
    resolve_archive_path,
    resolve_download_dir,
    sanitize_folder_name,
    set_data_dir_override,
)
from app.db import Database
from app.engine import (
    DownloadEngine,
    DownloadResult,
    build_download_options,
    build_extract_options,
    build_format_selector,
    find_ffmpeg,
    find_js_runtime,
    has_ejs_solver,
)
from app.engine.postprocess import _best_thumbnail_url, _collect_existing_subtitle_tracks, _make_entry_url
from app.engine.types import DownloadProgress, YtDlpLogCapture
from app.models import (
    AppSettings,
    BrowserCookieSource,
    ErrorCategory,
    ItemStatus,
    QualityPreset,
    QueueItem,
)
from app.queue import QueueManager
from app.recovery import check_disk_space, discover_unmerged_groups, probe_media
from app.recovery.probe import _atomic_replace_windows
from app.thumbnails import make_placeholder_thumbnail, rounded_pixmap
from app.traffic import format_bytes, format_duration, format_speed


def test_config_sanitization_and_paths(tmp_path: Path) -> None:
    assert sanitize_folder_name("CON") == "_CON"
    assert sanitize_folder_name("COM1") == "_COM1"
    assert sanitize_folder_name('a<b>c:d"e/f\\g|h?i*j') == "a b c d e f g h i j"
    assert sanitize_folder_name("...", fallback="Fallback") == "Fallback"
    assert len(sanitize_folder_name("X" * 200)) <= 100

    set_data_dir_override(tmp_path)
    try:
        assert get_default_archive_path() == tmp_path.resolve() / "archive.txt"
        assert get_default_download_dir().name == "YouTube Downloader"
        s = AppSettings(download_dir=str(tmp_path / "dl"), archive_file=str(tmp_path / "arch.txt"))
        assert resolve_download_dir(s).is_dir()
        assert resolve_archive_path(s).parent.is_dir()
        log_path = configure_logging()
        assert log_path.name == "app.log"
    finally:
        set_data_dir_override(None)


def test_database_concurrent_mutations_history_and_playlists(tmp_db: Database, tmp_path: Path) -> None:
    pl = tmp_db.upsert_playlist(
        url="https://www.youtube.com/playlist?list=PLCONC",
        title="Concurrent Test",
        uploader="Tester",
        quality="1080p",
        output_dir=str(tmp_path),
        video_count=20,
        auto_update=True,
    )
    assert tmp_db.get_playlist(pl.id) is not None
    assert len(tmp_db.list_playlists(auto_update_only=True)) == 1
    tmp_db.set_playlist_auto_update(pl.id, False)
    assert len(tmp_db.list_playlists(auto_update_only=True)) == 0
    tmp_db.set_playlist_auto_update(pl.id, True)

    errors: list[Exception] = []

    def _writer(worker_id: int) -> None:
        try:
            batch = [
                QueueItem(
                    id=None,
                    playlist_id=pl.id,
                    playlist_title=pl.title,
                    video_id=f"w{worker_id}_v{i}",
                    url=f"https://www.youtube.com/watch?v=w{worker_id}_v{i}",
                    title=f"Worker {worker_id} Video {i}",
                    playlist_index=worker_id * 100 + i,
                )
                for i in range(15)
            ]
            tmp_db.add_queue_items(batch)
            tmp_db.log_traffic_event("info", ErrorCategory.NETWORK_TIMEOUT, f"worker {worker_id} wrote")
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_writer, args=(w,)) for w in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)
    assert errors == []
    assert len(tmp_db.list_queue_items()) == 60
    assert len(tmp_db.list_traffic_events()) >= 4

    # Pause / resume / remove / clear completed / history search / traffic clear
    items = tmp_db.list_queue_items()
    tmp_db.mark_item_completed(items[0], file_path="done.mp4", file_size_bytes=1234)
    assert tmp_db.is_video_completed(items[0].video_id) is True
    assert len(tmp_db.list_history(search="Worker 0")) >= 1
    assert len(tmp_db.list_history(status=ItemStatus.COMPLETED.value)) == 1
    assert tmp_db.clear_completed_items() == 1
    assert tmp_db.pause_all_active() >= 0
    assert tmp_db.resume_paused_items() >= 0
    tmp_db.remove_queue_item(items[1].id)
    assert tmp_db.get_queue_item(items[1].id) is None
    assert tmp_db.clear_history() >= 1
    assert tmp_db.clear_traffic_events() >= 4
    tmp_db.delete_playlist(pl.id)
    assert tmp_db.get_playlist(pl.id) is None


def test_engine_options_postprocess_and_log_capture(tmp_path: Path) -> None:
    logs: list[tuple[str, str]] = []
    cap = YtDlpLogCapture(on_message=lambda lvl, msg: logs.append((lvl, msg)))
    cap.debug("ignored")
    cap.warning("warn message")
    cap.error("err message")
    assert len(cap.warnings) == 1 and len(cap.errors) == 1
    assert len(logs) == 2

    # Format selectors for every preset
    for preset in QualityPreset:
        sel = build_format_selector(preset)
        assert isinstance(sel, str) and len(sel) > 0

    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    settings = AppSettings(
        download_dir=str(tmp_path),
        archive_file=str(tmp_path / "archive.txt"),
        cookie_source=BrowserCookieSource.COOKIES_FILE.value,
        cookies_file_path=str(cookies),
        embed_subtitles=True,
        subtitle_languages="en,hi",
        include_auto_subtitles=True,
        stream_buffer_mb=16,
    )
    ext_opts = build_extract_options(settings, logger_obj=cap, single_video_only=True)
    assert ext_opts["noplaylist"] is True
    assert ext_opts["cookiefile"] == str(cookies)

    item = QueueItem(
        id=1,
        video_id="abc123",
        url="https://www.youtube.com/watch?v=abc123",
        title="Test Video",
        playlist_index=1,
        output_dir=str(tmp_path),
    )
    from app.engine import FFmpegInfo

    dl_opts = build_download_options(
        item=item,
        settings=settings,
        archive_path=tmp_path / "archive.txt",
        ffmpeg_info=FFmpegInfo(path="ffmpeg", source="system"),
        defer_merge=True,
        logger_obj=cap,
    )
    assert dl_opts["concurrent_fragment_downloads"] == 1
    assert dl_opts["noresizebuffer"] is True
    assert dl_opts["buffersize"] == 16 * 1024 * 1024
    assert dl_opts["writesubtitles"] is True
    assert dl_opts["subtitleslangs"] == ["en", "hi"]

    # Postprocess helpers
    assert _best_thumbnail_url({"thumbnails": [{"url": "https://example.com/u1.jpg", "width": 100}, {"url": "https://example.com/u2.jpg", "width": 800}]}) == "https://example.com/u2.jpg"
    assert _best_thumbnail_url({"thumbnail": "https://example.com/fallback.jpg"}) == "https://example.com/fallback.jpg"
    assert "watch?v=xyz" in _make_entry_url({"id": "xyz"})
    sub = tmp_path / "Test Video [abc123].en.srt"
    sub.write_text("1\n00:00:00,000 --> 00:00:01,000\nHi\n", encoding="utf-8")
    tracks = _collect_existing_subtitle_tracks(tmp_path, "Test Video [abc123]")
    assert len(tracks) == 1

    # Environment probe helpers do not raise
    _ = find_ffmpeg("")
    _ = find_js_runtime()
    _ = has_ejs_solver()


def test_engine_extract_failure_and_network_drop(tmp_path: Path, sample_settings: AppSettings) -> None:
    class _DroppingYdl:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            raise RuntimeError("HTTP Error 503: Service Unavailable")

        def download(self, urls):
            raise RuntimeError("Connection reset by peer mid-download")

    eng = DownloadEngine(ydl_factory=_DroppingYdl)
    try:
        eng.extract_url("https://www.youtube.com/watch?v=drop1", sample_settings)
        raise AssertionError("Expected exception on 503")
    except RuntimeError as exc:
        assert "503" in str(exc)

    item = QueueItem(
        id=1,
        video_id="drop1",
        url="https://www.youtube.com/watch?v=drop1",
        title="Dropping Video",
        playlist_index=1,
        output_dir=str(tmp_path),
    )
    res = eng.download_item(item, sample_settings, tmp_path / "archive.txt", cancel_event=threading.Event())
    assert res.success is False
    assert "503" in res.error_message or "Connection reset" in res.error_message


def test_recovery_corrupted_partial_and_atomic_replace(tmp_path: Path) -> None:
    # Corrupted .part file must be preserved & NEVER treated as a complete pair
    bad_video = tmp_path / "Clip [id1].f137.mp4.part"
    bad_video.write_bytes(b"corrupt partial bytes")
    good_audio = tmp_path / "Clip [id1].f140.m4a"
    good_audio.write_bytes(b"audio bytes")
    groups = discover_unmerged_groups(tmp_path, ffmpeg_path=None)
    assert len(groups) == 1
    assert groups[0].is_complete_pair is False
    assert bad_video.is_file()

    # Probe nonexistent / corrupt media fails cleanly without crashing
    ff = find_ffmpeg("")
    if ff:
        corrupt = tmp_path / "garbage.mp4"
        corrupt.write_bytes(b"not a real mp4 file")
        pr = probe_media(ff.path, corrupt)
        assert pr.readable is False

    # Disk space check works cleanly for small requirement
    ok, free, _req = check_disk_space(tmp_path, 1024)
    assert ok is True and free > 0

    # Atomic replace succeeds even after transient PermissionError retry
    src = tmp_path / "src.tmp"
    dst = tmp_path / "dst.mp4"
    src.write_bytes(b"new")
    dst.write_bytes(b"old")
    calls = {"n": 0}
    orig_replace = __import__("os").replace

    def _flaky_replace(a, b):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError("transient lock")
        return orig_replace(a, b)

    with patch("app.recovery.probe.os.replace", side_effect=_flaky_replace), patch("app.recovery.probe.time.sleep"):
        _atomic_replace_windows(src, dst, retries=3)
    assert dst.read_bytes() == b"new"
    assert calls["n"] == 2


def test_queue_manager_network_drop_429_exhaustion_and_controls(
    qapp, tmp_db: Database, sample_playlist, tmp_path: Path
) -> None:
    s = tmp_db.load_settings()
    s.rate_limit_pause_seconds = 1
    s.rate_limit_max_auto_resumes = 1
    s.max_retries = 2
    tmp_db.save_settings(s)

    qm = QueueManager(db=tmp_db, manage_startup=False)
    qm._tick_timer.stop()

    # Enqueue selected preserves original ordering and skips duplicates
    added, skipped = qm.enqueue_selected(sample_playlist, selected_indices=[1, 3], start_immediately=False)
    assert added == 2 and skipped == 0
    added2, skipped2 = qm.enqueue_selected(sample_playlist, selected_indices=[1, 3], start_immediately=False)
    assert added2 == 0 and skipped2 == 2

    items = tmp_db.list_queue_items()
    assert [i.playlist_index for i in items] == [1, 3]

    # Network drop mid-download triggers retry scheduling
    qm._handle_download_error(items[0], DownloadResult(success=False, error_message="Connection reset by peer"))
    refreshed = tmp_db.get_queue_item(items[0].id)
    assert refreshed.status == ItemStatus.RETRYING.value
    assert refreshed.retry_count == 1

    # Exhaust HTTP 429 auto-resume limit -> pauses safely without infinite loops
    qm._handle_download_error(items[0], DownloadResult(success=False, error_message="HTTP Error 429: Too Many Requests"))
    assert qm.recovery_state.active is True
    qm._handle_download_error(items[0], DownloadResult(success=False, error_message="HTTP Error 429: Too Many Requests"))
    assert qm.is_paused is True

    # Manual controls: retry_failed, pause, resume, remove, clear_completed, progress emit
    qm._on_download_progress(items[0].id, DownloadProgress(percent=50.0, speed_bps=1024.0, eta_seconds=10))
    qm.pause()
    assert qm.is_paused is True
    qm.resume()
    assert qm.is_paused is False
    qm.retry_failed()
    qm.remove_item(items[1].id)
    assert tmp_db.get_queue_item(items[1].id) is None
    qm.clear_completed()
    qm.shutdown()


def test_thumbnails_and_traffic_formatters(qapp) -> None:
    from PySide6.QtGui import QPixmap

    ph = make_placeholder_thumbnail(160, 90)
    assert not ph.isNull() and ph.width() == 160
    img = QImage(160, 90, QImage.Format.Format_ARGB32)
    img.fill(0xFF223344)
    rp = rounded_pixmap(QPixmap.fromImage(img), 120, 68, radius=6)
    assert not rp.isNull() and rp.width() == 120

    assert format_bytes(0) == "0 B"
    assert "MB" in format_bytes(2 * 1024 * 1024)
    assert format_speed(0) == ""
    assert "MB/s" in format_speed(2 * 1024 * 1024)
    assert format_duration(None) == "--:--"
    assert format_duration(125) == "02:05"
    assert time.time() > 0
