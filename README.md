<div align="center">

<img src="assets/banner.png" alt="YouTube Playlist Downloader Banner" width="100%" />

# YouTube Playlist Downloader

**A completely offline Windows desktop application for sequential YouTube playlist downloads, embedded subtitles, single-pass FFmpeg merging, and Smart Recovery.**

[![Release](https://img.shields.io/badge/release-v1.0.0-E11D48?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/releases)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-0D0F12?style=flat-square)](#system-requirements)
[![Python](https://img.shields.io/badge/python-3.12-38BDF8?style=flat-square)](#technology-stack)
[![Engine](https://img.shields.io/badge/engine-yt--dlp%20%2B%20FFmpeg-10B981?style=flat-square)](#technology-stack)
[![License](https://img.shields.io/badge/license-MIT-94A3B8?style=flat-square)](LICENSE)

[**Download Windows Installer / Portable EXE**](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest) · [**Design System (`DESIGN.md`)**](DESIGN.md) · [**Report a Bug**](.github/ISSUE_TEMPLATE/bug_report.md) · [**Changelog**](CHANGELOG.md)

</div>

---

> **Responsible Use:** Use this application only for videos you own or are authorized to download, respecting YouTube's Terms of Service and applicable copyright restrictions. No login system, no cloud server, no telemetry, and no subscription.

---

## Screenshots

Captured directly from the running PySide6 desktop application styled with the **Obsidian Precision** design system created in Google Stitch (`DESIGN.md`):

| Main Dashboard | Playlist Analysis & Selection |
| :---: | :---: |
| ![Main Dashboard](docs/screenshots/01_dashboard.png) | ![Playlist Analysis](docs/screenshots/02_playlist_analysis.png) |
| **Video Selection & Filtering** | **Active Queue & Smart Recovery** |
| ![Video Selection](docs/screenshots/03_video_selection.png) | ![Active Queue](docs/screenshots/04_active_queue.png) |
| **Download Completion** | **SQLite Download History** |
| ![Download Completion](docs/screenshots/05_completion.png) | ![Download History](docs/screenshots/06_history.png) |

<p align="center">
  <img src="docs/screenshots/07_settings.png" alt="Settings — Subtitles & Performance" width="88%" />
</p>

---

## Features

- **Obsidian Precision Desktop UI** — Persistent left sidebar (`Dashboard`, `Analyze`, `Queue`, `History`, `Playlists`, `Repair`, `Settings`), monochrome vector icons, tabular metrics, loading skeletons, empty states, completion banners, and collapsible Live Log.
- **Playlist Analysis & Video Selection** — Inspect playlist title, cover thumbnail, channel, video count, and total duration before downloading; search/filter titles, select/deselect individual videos, skip already-completed videos, and preserve exact original playlist numbering (`001 - Title [id].mp4`).
- **Strict Single-Request Safe Mode** — Downloads **strictly 1 video and 1 HTTP request at a time** (`concurrent_fragment_downloads = 1`) with polite configurable delays (`5–10s` default) between videos and tracked playlist update checks.
- **Maximum Safe Single-Stream Throughput** — Bundles the offline **`yt-dlp-ejs`** JS challenge solver (paired with local Node.js when installed) to eliminate `n`-challenge throttling and missing formats, plus a fixed `16 MB` RAM buffer (`buffersize` + `noresizebuffer`, configurable `1–128 MB`) and `10 MB` single-stream chunk size.
- **Embedded Subtitles Inside Videos** — Downloads manual subtitles (with optional auto-generated caption fallback) in configured languages (`en`, comma-separated lists like `en,hi,es`, or `all`) and embeds them directly inside the video container (`mov_text` in `MP4`, `srt`/`ass` in `MKV`) with ISO-639 language tags.
- **Single-Pass FFmpeg Merging & Recovery (No Stuck at 99%)**:
  - Merges video + audio + subtitles in **one** stream-copy pass (`-c:v copy -c:a copy`) instead of 3 separate rewrites.
  - Streams **live FFmpeg merge progress** (`● Merging · 64% (11:34 / 18:05)`).
  - Writes atomically to `.merging.<ext>`, verifies streams and duration via `ffmpeg -i` (no `ffprobe` required), replaces safely with Windows lock retries, and only cleans up intermediates or writes `archive.txt` after verification passes.
  - Automatic fallback ladder: target container + subtitles → `MKV` + subtitles → video + audio only (never loses multi-GB downloads).
  - **Repair Unmerged** workspace scans any download folder for leftover `.fXXX` streams from earlier interrupted downloads and merges complete pairs cleanly while preserving incomplete `.part` files.
- **Smart Traffic Protection & Smart Recovery** — Classifies HTTP `429`, bot verification, HTTP `403`, HTTP `5xx`, throttling, unavailable/private/deleted videos, missing FFmpeg, low disk space, and network timeouts; pauses automatically on `429` with a live countdown banner and auto-resumes when cooldown expires.
- **Battery-Efficient & Silent Auto-Resume on Windows Restart** — Zero idle polling (`QTimer.setSingleShot` sleeps directly until exact deadlines instead of waking every second), pauses UI repaints while hidden/minimized, throttles SQLite progress writes (`10s` default / `15s` on battery), runs at `BELOW_NORMAL` priority in background/battery mode, enforces single-instance IPC, embeds Windows `VERSIONINFO` + `AppUserModelID` so **Task Manager → Processes (CPU/RAM)** and **Task Manager → Startup apps** both display **YouTube Playlist Downloader** (not `Python`), keeps the per-user Startup entry (`--background`, no admin required) registered while enabled, silently resumes unfinished/paused/errored downloads after a `15s` network settle delay with zero visible window or popups, and exits immediately when nothing needs downloading so zero background resources linger. (`run.bat` launches `dist\YouTubeDownloader.exe --data-dir data` when built, preserving your local `data\` database.)
- **Offline Persistence & Browser Cookies** — Local SQLite history (with search, status filter, and CSV export) bidirectionally synced with `archive.txt`, crash/restart resume, tracked playlist auto-updates, and optional local browser cookies / `cookies.txt` (no password ever requested or stored).

---

## Installation

### Option 1: Windows Installer (Recommended)
1. Download **`YouTubeDownloader-Setup-1.0.0.exe`** from the [**Latest Release**](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest).
2. Run the installer and follow the setup wizard (creates a Start Menu entry and optional desktop shortcut).
3. Launch **YouTube Playlist Downloader**.

### Option 2: Portable Standalone EXE
1. Download **`YouTubeDownloader.exe`** from the [**Latest Release**](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest).
2. Place it in any writable folder and double-click to run. SQLite history, `archive.txt`, and logs are stored beside the EXE inside `data\`.

### System Requirements
- Windows 10 or Windows 11 (64-bit)
- FFmpeg and offline `yt-dlp-ejs` challenge solver scripts are **bundled** inside both the installer and portable EXE.
- Node.js (`v22+`, optional) enables local offline YouTube JS challenge solving.

---

## Usage

1. **Paste a URL** — Open **Dashboard** (or press `Ctrl+L`), paste a YouTube video or playlist URL, and click **Paste** if using the clipboard.
2. **Analyze the playlist** — Click **Analyze** to preview the cover thumbnail, channel, video count, and total duration without starting downloads yet.
3. **Select videos** — Use checkboxes, title search, **Select all**, **Deselect all**, or **Skip completed**. Original playlist numbering is preserved automatically.
4. **Choose quality & options** — Pick `1080p`, `720p`, `4K`, `2K`, `480p`, `Best Available`, or `MP3 Audio`. Configure subtitle languages, RAM buffer, delays, or browser cookies inside **Settings**.
5. **Start downloading** — Click **Queue selected** (or **Download** on the Dashboard to queue immediately). Follow progress inside **Queue** or expand **Live log**.
6. **Retry failures / Recover leftovers** — Click **Retry failed** for transient errors, **Resume now** on the Smart Recovery banner, or open **Repair** to scan and merge leftover `.fXXX` files from previous interrupted downloads.
7. **Locate files** — Click **Open folder** on any completed item, in the Completion banner, or in **History**.

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| Language | Python `3.12` |
| Desktop UI | `PySide6` (`6.12.1`) + monochrome SVG icons |
| Design System | Google Stitch (`Obsidian Precision`, [DESIGN.md](DESIGN.md)) |
| Download Engine | `yt-dlp` (`2026.12.12`) + `yt-dlp-ejs` (`0.9.0`) |
| Video / Audio / Subtitles | FFmpeg (`imageio-ffmpeg 0.8.2`, single-pass stream copy) |
| Persistence | SQLite 3 (WAL mode) + `archive.txt` sync |
| Testing | `pytest` (`9.2.0`) |
| Packaging | `PyInstaller` (`6.22.3`) + Inno Setup (`packaging/installer.iss`) |
| CI/CD | GitHub Actions (`.github/workflows/release.yml`) |

---

## Architecture

```mermaid
flowchart LR
    UI["PySide6 Desktop Shell\n(Dashboard / Analyze / Queue / History / Repair / Settings)"]
    TH["ThumbnailLoader\n(1-req/time LRU + Disk Cache)"]
    QM["QueueManager\n(Timer-Driven Sequential Controller)"]
    TR["Smart Traffic Protection\n(Error Classifier + Backoff + Recovery)"]
    DL["DownloadEngine\n(yt-dlp + yt-dlp-ejs + 16 MB Buffer)"]
    MR["media_recovery.py\n(Single-Pass FFmpeg Mux + Verify + Repair)"]
    DB["SQLite WAL DB\n+ archive.txt Sync"]

    UI --> QM
    UI --> TH
    QM --> DB
    QM --> TR
    QM --> DL
    DL --> MR
    MR --> DB
```

---

## Project Structure

```text
├── app/
│   ├── main.py              # Entry point, window icon & Obsidian Precision theme
│   ├── config.py            # Portable data paths, sanitization & rotating logs
│   ├── models.py            # Dataclasses, enums & validated AppSettings
│   ├── database.py          # SQLite WAL persistence, safe migrations & archive sync
│   ├── traffic.py           # Error classifier, exponential backoff & throttle guard
│   ├── media_recovery.py    # Single-pass FFmpeg merger, prober & unmerged repair
│   ├── downloader.py        # Strict 1-request yt-dlp wrapper + yt-dlp-ejs integration
│   ├── queue_manager.py     # Sequential queue, analyze/select & Smart Recovery
│   ├── thumbnails.py        # Sequential LRU thumbnail fetcher & rounded placeholders
│   └── ui/
│       ├── icons.py         # Crisp monochrome SVG vector icons
│       ├── theme.py         # Stitch DESIGN.md QSS stylesheet tokens
│       ├── widgets.py       # Reusable pills, cards, skeletons, banners & rows
│       ├── views.py         # History, Playlists, Repair & Traffic, Settings views
│       ├── dialogs.py       # Thin modal dialog wrappers
│       └── main_window.py   # 220px sidebar shell & workspace pages
├── assets/                  # App icon (.svg/.png/.ico), banner & social preview
├── docs/screenshots/        # Genuine screenshots of the running desktop app
├── packaging/               # PyInstaller spec, Inno Setup script & asset generators
├── tests/                   # Automated unit, FFmpeg integration & GUI QA tests
├── .github/                 # CI/CD release workflow, issue & PR templates
├── DESIGN.md                # Google Stitch Obsidian Precision design system
├── PROJECT_AUDIT.md         # Phase 1 technical & repository audit
├── IMPLEMENTATION_PLAN.md   # Phased redesign & publication roadmap
└── PROGRESS.md              # Timestamped execution & verification log
```

---

## Development Setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt

# Run the desktop application
.\.venv\Scripts\python.exe main.py

# Run automated QA tests
.\.venv\Scripts\python.exe -m pytest -v

# Regenerate icons/banners or build portable EXE
.\.venv\Scripts\python.exe packaging\generate_assets.py
powershell -ExecutionPolicy Bypass -File packaging\build_exe.ps1 -Clean
```

---

## Troubleshooting

| Issue | Solution |
| :--- | :--- |
| **`HTTP 429 (Too Many Requests)`** | Wait for the Smart Recovery countdown to finish, keep inter-video delay at `5–10s` or higher, and avoid checking updates on many playlists rapidly. |
| **`Sign in to confirm you're not a bot`** | Open **Settings → Cookies & FFmpeg**, select your browser (close it first if locked on Windows) or a Netscape `cookies.txt` file, then resume. |
| **`n challenge solving failed` / slow speed** | Ensure Node.js (`v22+`) is installed on PATH and `yt-dlp-ejs` is present (already bundled in release builds). Check **Settings → Subtitles & Performance → JS throttling solver**. |
| **Previous download stuck at 99%** | Open **Repair** from the left sidebar, select the download folder, click **Scan folder**, and merge any complete `.fXXX` pairs without re-downloading. |
| **MP4 subtitle / codec incompatibility** | Keep **Auto-fallback to MKV** enabled under **Settings → Subtitles & Performance** so video, audio, and subtitles are always preserved. |

---

## License

Released under the [MIT License](LICENSE). Third-party runtime dependencies (`yt-dlp`, `PySide6` / Qt, `FFmpeg` via `imageio-ffmpeg`, `yt-dlp-ejs`) remain subject to their respective licenses (including LGPL/GPL components for FFmpeg binaries and LGPLv3 for Qt/PySide6 dynamic libraries).
