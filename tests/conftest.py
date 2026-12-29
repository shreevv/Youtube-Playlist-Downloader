"""Shared pytest fixtures for database, playlist payloads, Qt app & mocked yt-dlp."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app.db import Database
from app.models import AppSettings, ExtractedPlaylist, QueueItem


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    """Shared headless Qt application instance for GUI and QObject tests."""
    return QApplication.instance() or QApplication([])


@pytest.fixture
def sample_settings(tmp_path: Path) -> AppSettings:
    """Deterministic temporary settings isolated from user data directories."""
    return AppSettings(
        download_dir=str(tmp_path / "downloads"),
        archive_file=str(tmp_path / "archive.txt"),
        delay_min_seconds=0,
        delay_max_seconds=0,
        max_retries=3,
        base_retry_delay_seconds=5,
        rate_limit_pause_seconds=60,
        rate_limit_max_auto_resumes=3,
        auto_resume_on_429=True,
    )


@pytest.fixture
def tmp_db(tmp_path: Path, sample_settings: AppSettings) -> Database:
    """Temporary SQLite WAL Database pre-configured with sample_settings."""
    db = Database(tmp_path / "test.db")
    db.save_settings(sample_settings)
    yield db
    db.close()


@pytest.fixture
def sample_playlist() -> ExtractedPlaylist:
    """Sample 3-video playlist preserving exact original ordering."""
    entries = [
        QueueItem(
            id=None,
            video_id="vid_001",
            url="https://www.youtube.com/watch?v=vid_001",
            title="Intro Lecture",
            uploader="Test Channel",
            playlist_index=1,
            duration_seconds=120,
        ),
        QueueItem(
            id=None,
            video_id="vid_002",
            url="https://www.youtube.com/watch?v=vid_002",
            title="Core Concepts",
            uploader="Test Channel",
            playlist_index=2,
            duration_seconds=340,
        ),
        QueueItem(
            id=None,
            video_id="vid_003",
            url="https://www.youtube.com/watch?v=vid_003",
            title="Summary",
            uploader="Test Channel",
            playlist_index=3,
            duration_seconds=180,
        ),
    ]
    return ExtractedPlaylist(
        url="https://www.youtube.com/playlist?list=PLTEST123",
        title="Sample Course",
        uploader="Test Channel",
        is_playlist=True,
        entries=entries,
        thumbnail_url="https://example.com/thumb.jpg",
        total_duration_seconds=640,
    )


@pytest.fixture
def mock_ytdlp_payload() -> dict[str, Any]:
    """Raw yt-dlp flat playlist extraction payload for mocking."""
    return {
        "id": "PLMOCK001",
        "title": "Mock Playlist",
        "uploader": "Mock Creator",
        "thumbnails": [{"url": "https://example.com/s.jpg", "width": 120}, {"url": "https://example.com/l.jpg", "width": 640}],
        "entries": [
            {"id": "aaa111", "title": "First", "duration": 60, "url": "https://www.youtube.com/watch?v=aaa111"},
            {"id": "bbb222", "title": "[Private video]", "duration": None},
            {"id": "ccc333", "title": "Third", "duration": 90, "webpage_url": "https://www.youtube.com/watch?v=ccc333"},
        ],
    }
