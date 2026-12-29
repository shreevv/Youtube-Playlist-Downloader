"""Tests for headless ytpd-cli sharing Database, DownloadEngine & Watch Mode."""

from __future__ import annotations

import json
from pathlib import Path

from app import cli
from app.db import Database
from app.engine import DownloadResult
from app.models import ExtractedPlaylist, QueueItem


class _FakeEngine:
    def __init__(self, playlist: ExtractedPlaylist, should_fail: bool = False) -> None:
        self._playlist = playlist
        self._should_fail = should_fail
        self.downloaded_ids: list[str] = []

    def extract_url(self, url, settings, quality=None, single_video_only=False):
        return self._playlist

    def download_item(self, item, settings, archive_path, *, cancel_event, **kwargs):
        self.downloaded_ids.append(item.video_id)
        if self._should_fail:
            return DownloadResult(success=False, error_message="network drop mid-download")
        out = Path(item.output_dir) / f"{item.video_id}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"mp4data")
        return DownloadResult(success=True, file_path=str(out), file_size_bytes=7)


def test_cli_status_analyze_json(tmp_path: Path, sample_playlist: ExtractedPlaylist, capsys) -> None:
    db_path = tmp_path / "cli.db"
    fake = _FakeEngine(sample_playlist)

    rc = cli.main(
        ["--data-dir", str(tmp_path), "status", "--json"],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: fake,
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tracked_playlists"] == 0
    assert payload["queue"]["waiting"] == 0

    rc2 = cli.main(
        ["--data-dir", str(tmp_path), "analyze", sample_playlist.url, "--json"],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: fake,
    )
    assert rc2 == 0
    analyzed = json.loads(capsys.readouterr().out)
    assert analyzed["video_count"] == 3
    assert [e["id"] for e in analyzed["entries"]] == ["vid_001", "vid_002", "vid_003"]


def test_cli_watch_mode_sync_and_download(tmp_path: Path, sample_playlist: ExtractedPlaylist, capsys) -> None:
    db_path = tmp_path / "sync.db"
    db = Database(db_path)
    db.upsert_playlist(
        url=sample_playlist.url,
        title=sample_playlist.title,
        auto_update=True,
        output_dir=str(tmp_path / "out"),
    )
    # Mark first video already completed -> Watch Mode must queue ONLY the 2 new videos!
    db.mark_item_completed(
        QueueItem(id=None, video_id="vid_001", url="u1", title="Intro Lecture", playlist_index=1),
        file_path="existing.mp4",
    )
    db.close()

    fake = _FakeEngine(sample_playlist)
    # Dry run first
    rc_dry = cli.main(
        ["--data-dir", str(tmp_path), "sync", "--dry-run"],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: fake,
    )
    assert rc_dry == 0
    assert "2 new video(s)" in capsys.readouterr().out
    assert fake.downloaded_ids == []

    # Real sync + sequential download
    rc = cli.main(
        ["--data-dir", str(tmp_path), "sync", "--download"],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: fake,
    )
    assert rc == 0
    assert fake.downloaded_ids == ["vid_002", "vid_003"]


def test_cli_download_failure_and_repair_scan(tmp_path: Path, sample_playlist: ExtractedPlaylist, capsys) -> None:
    db_path = tmp_path / "fail.db"
    fake = _FakeEngine(sample_playlist, should_fail=True)
    rc = cli.main(
        ["--data-dir", str(tmp_path), "download", sample_playlist.url, "--quality", "720p"],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: fake,
    )
    assert rc == 1
    out = capsys.readouterr().out
    assert "network drop mid-download" in out

    # Repair scan on empty folder exits cleanly
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    rc_rep = cli.main(
        ["--data-dir", str(tmp_path), "repair", str(empty_dir)],
        db_factory=lambda _p: Database(db_path),
        engine_factory=lambda: fake,
    )
    assert rc_rep == 0
    assert "Found 0 unmerged group(s)" in capsys.readouterr().out
