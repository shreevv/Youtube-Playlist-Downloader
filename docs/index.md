# YouTube Playlist Downloader

**A completely offline Windows desktop application for sequential YouTube playlist downloads, embedded subtitles, single-pass FFmpeg merging, Smart Recovery, and ultra-low battery usage.**

!!! info "Responsible Use"
    Use this application only for videos you own or are authorized to download, respecting YouTube's Terms of Service and applicable copyright restrictions. No login system, no cloud server, no telemetry, and no subscription.

## Highlights

- **Obsidian Precision UI** — PySide6 dark desktop shell with persistent sidebar navigation (`Dashboard`, `Analyze`, `Queue`, `History`, `Playlists`, `Repair`, `Settings`), vector icons, thumbnails, loading skeletons, and empty states.
- **Strict Single-Request Safe Mode** — Downloads 1 video and 1 HTTP request at a time (`concurrent_fragment_downloads = 1`) with polite delays (`5–10s` default) and offline `yt-dlp-ejs` JS challenge solving.
- **Single-Pass FFmpeg Merging & Embedded Subtitles** — Merges video + audio + subtitles in one `-c:v copy -c:a copy` pass with live progress, atomic `.merging.<ext>` commit, `ffmpeg -i` verification, and automatic `MP4 → MKV` fallback.
- **Battery-Efficient Silent Restart Resume** — Single-shot adaptive wakeups (`0` idle polling), throttled SQLite commits, `BELOW_NORMAL` priority on battery/background, embedded Windows `VERSIONINFO` for Task Manager visibility, and silent `--background` boot resume that exits immediately when idle.

## Screenshots

| Main Dashboard | Playlist Analysis |
| :---: | :---: |
| ![Main Dashboard](screenshots/01_dashboard.png) | ![Playlist Analysis](screenshots/02_playlist_analysis.png) |
| **Video Selection** | **Active Queue & Smart Recovery** |
| ![Video Selection](screenshots/03_video_selection.png) | ![Active Queue](screenshots/04_active_queue.png) |
| **Completion** | **Download History** |
| ![Download Completion](screenshots/05_completion.png) | ![Download History](screenshots/06_history.png) |

![Settings](screenshots/07_settings.png)

## Quick Links

- [Installation Guide](installation.md) — Windows Installer, Portable ZIP/EXE, SHA-256 checksums, and source setup.
- [Configuration Reference](configuration.md) — Every setting covering quality, subtitles, traffic protection, cookies, battery, and startup resume.
- [Architecture Overview](architecture.md) — Component, FFmpeg merge, and silent background startup diagrams.
- [FAQ & Troubleshooting](faq.md) — Solutions for HTTP 429, bot checks, Task Manager visibility, and Repair Unmerged.
- [Roadmap](roadmap.md) — Completed milestones and planned improvements.
