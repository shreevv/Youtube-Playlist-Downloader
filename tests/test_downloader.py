"""Unit tests for yt-dlp option builders, URL helpers, extraction, and download hooks."""

from __future__ import annotations

import threading
from pathlib import Path

from app.downloader import (
    DownloadEngine,
    build_cookie_options,
    build_download_options,
    build_format_selector,
    is_playlist_url,
    is_supported_url,
    render_output_template,
)
from app.models import AppSettings, ItemStatus, QueueItem


class _FakeYDL:
    def __init__(self, opts, extract_result=None, hook_events=None, raise_exc=None):
        self.opts = opts
        self.extract_result = extract_result
        self.hook_events = hook_events or []
        self.raise_exc = raise_exc

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def extract_info(self, url, download=False):
        if not download:
            return self.extract_result
        for hook in self.opts.get("progress_hooks", []):
            for ev in self.hook_events:
                hook(ev)
        if self.raise_exc:
            raise self.raise_exc
        return {
            "_filename": str(Path(self.opts["outtmpl"]).parent / "002 - Python Variables.mp4"),
            "requested_downloads": [
                {"filepath": str(Path(self.opts["outtmpl"]).parent / "002 - Python Variables.mp4")}
            ],
        }


def test_url_helpers_and_format_selectors() -> None:
    assert is_supported_url("https://www.youtube.com/playlist?list=PL123")
    assert is_supported_url("https://youtu.be/dQw4w9WgXcQ")
    assert not is_supported_url("https://example.com/video")
    assert is_playlist_url("https://www.youtube.com/playlist?list=PL123")
    assert is_playlist_url("https://www.youtube.com/watch?v=abc&list=PL123")
    assert not is_playlist_url("https://www.youtube.com/watch?v=abc")

    assert build_format_selector("mp3") == "bestaudio/best"
    assert build_format_selector("best") == "bv*+ba/b"
    assert "height<=1080" in build_format_selector("1080p")
    assert "height<=2160" in build_format_selector("2160p")


def test_template_preserves_original_playlist_index(tmp_path: Path) -> None:
    settings = AppSettings(download_dir=str(tmp_path), output_template="%(playlist_index)03d - %(title)s.%(ext)s")
    item = QueueItem(
        id=1,
        video_id="abc",
        url="https://www.youtube.com/watch?v=abc",
        title="Python Loops",
        playlist_id=7,
        playlist_index=47,
    )
    assert render_output_template(item, settings) == "047 - %(title).120s [%(id)s].%(ext)s"

    single = QueueItem(id=2, video_id="xyz", url="https://www.youtube.com/watch?v=xyz", title="Solo")
    assert render_output_template(single, settings) == "%(title).120s [%(id)s].%(ext)s"


def test_cookie_options_and_adaptive_download_opts(tmp_path: Path) -> None:
    cookie_file = tmp_path / "cookies.txt"
    cookie_file.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")

    s_browser = AppSettings(cookie_source="chrome", cookie_profile="Default")
    assert build_cookie_options(s_browser)["cookiesfrombrowser"] == ("chrome", "Default", None, None)

    s_file = AppSettings(
        cookie_source="cookies_file",
        cookies_file_path=str(cookie_file),
        embed_subtitles=True,
        subtitle_languages="en,hi",
    )
    assert build_cookie_options(s_file)["cookiefile"] == str(cookie_file)

    from app.downloader import FFmpegInfo

    item = QueueItem(id=1, video_id="v1", url="https://www.youtube.com/watch?v=v1", title="Demo", output_dir=str(tmp_path))
    opts = build_download_options(
        item,
        s_file,
        tmp_path / "archive.txt",
        ffmpeg_info=FFmpegInfo(path="ffmpeg.exe", source="test"),
        adaptive_mode=True,
        defer_merge=True,
    )
    assert opts["http_chunk_size"] == 10 * 1024 * 1024
    assert opts["noplaylist"] is True
    assert opts["concurrent_fragment_downloads"] == 1
    assert opts["buffersize"] == 16 * 1024 * 1024
    assert opts["noresizebuffer"] is True
    assert opts["writesubtitles"] is True
    assert opts["writeautomaticsub"] is True
    assert opts["subtitleslangs"] == ["en", "hi"]
    assert opts["sleep_interval_subtitles"] == 3
    assert "download_archive" not in opts  # written only after merge verification!


def test_extract_playlist_preserves_order_and_marks_private(tmp_path: Path) -> None:
    fake_info = {
        "_type": "playlist",
        "title": "Learn Python",
        "uploader": "CodeChannel",
        "webpage_url": "https://www.youtube.com/playlist?list=PL99",
        "entries": [
            {"id": "v1", "title": "Introduction", "duration": 120},
            {"id": "v2", "title": "[Private video]", "duration": None},
            {"id": "v3", "title": "Loops", "duration": 300},
        ],
    }
    engine = DownloadEngine(ydl_factory=lambda opts: _FakeYDL(opts, extract_result=fake_info))
    extracted = engine.extract_url("https://www.youtube.com/playlist?list=PL99", AppSettings(download_dir=str(tmp_path)))

    assert extracted.is_playlist is True
    assert [e.playlist_index for e in extracted.entries] == [1, 2, 3]
    assert extracted.entries[0].title == "Introduction"
    assert extracted.entries[1].status == ItemStatus.SKIPPED.value
    assert extracted.entries[2].url == "https://www.youtube.com/watch?v=v3"


def test_download_item_progress_and_cancel(tmp_path: Path) -> None:
    out_file = tmp_path / "002 - Python Variables.mp4"
    out_file.write_bytes(b"demo")
    events = [
        {"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100, "speed": 500_000, "eta": 2, "filename": str(out_file)},
        {"status": "finished", "filename": str(out_file)},
    ]
    engine = DownloadEngine(ydl_factory=lambda opts: _FakeYDL(opts, hook_events=events))
    item = QueueItem(id=2, video_id="v2", url="https://www.youtube.com/watch?v=v2", title="Python Variables", output_dir=str(tmp_path), playlist_id=1, playlist_index=2)
    seen = []
    res = engine.download_item(
        item,
        AppSettings(download_dir=str(tmp_path)),
        tmp_path / "archive.txt",
        cancel_event=threading.Event(),
        on_progress=lambda p: seen.append(p.percent),
    )
    assert res.success is True
    assert res.file_size_bytes == 4
    assert 50.0 in seen

    cancel_ev = threading.Event()
    cancel_ev.set()
    res_cancel = engine.download_item(
        item,
        AppSettings(download_dir=str(tmp_path)),
        tmp_path / "archive.txt",
        cancel_event=cancel_ev,
    )
    assert res_cancel.cancelled is True
