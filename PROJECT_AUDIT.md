# Project Audit — YouTube Playlist Downloader

**Audit Date:** 2026-12-27 20:12 +05:30  
**Workspace:** `d:\Youtube Playlist Downloader`  
**Git Remote:** `origin https://github.com/shreevv/Youtube-Playlist-Downloader.git` (branch `main`, 2 commits: `113a225`, `4de8653`)

---

## 1. Current Architecture & Stack

| Component | Technology / Version |
| :--- | :--- |
| Language | Python `3.12.10` (`.venv`) |
| Desktop UI | PySide6 `6.12.1` |
| Download Engine | `yt-dlp 2026.12.12` + `yt-dlp-ejs 0.9.0` (offline JS challenge solver) |
| JS Runtime | Node.js `v26.13.1` (`C:\Program Files\nodejs\node.exe`) |
| Media Processing | `imageio-ffmpeg 0.8.2` (`ffmpeg-win-x86_64-v9.0.2.exe`, no `ffprobe`) |
| Persistence | SQLite 3 (stdlib, WAL mode) + `archive.txt` bidirectional sync |
| Testing | `pytest 9.2.0` (18 passing unit/integration/offscreen GUI tests) |
| Packaging | PyInstaller `6.22.3` (`packaging/youtube_downloader.spec`, `dist/YouTubeDownloader.exe`, `96.7 MB`) |

### Source Inventory
- `app/models.py` — Dataclasses/Enums (`QualityPreset`, `ItemStatus`, `ErrorCategory`, `BrowserCookieSource`, `AppSettings`, `PlaylistRecord`, `QueueItem`, `HistoryEntry`, `TrafficEvent`, `ExtractedPlaylist`, `RecoveryState`)
- `app/config.py` — Portable-first data paths, Windows filename sanitization, rotating log handler
- `app/database.py` — Thread-safe SQLite storage (`settings`, `playlists`, `queue_items`, `completed_videos`, `history`, `traffic_events`) + `archive.txt` sync
- `app/traffic.py` — Error classifier (HTTP 429/403/5xx, bot verification, throttling, unavailable, missing FFmpeg, low disk space, network/timeout), backoff policy, throttle detector
- `app/media_recovery.py` — Single-pass FFmpeg muxer (`-c:v copy -c:a copy`), embedded subtitle tagging (`mov_text`/`srt`), `ffmpeg -i` media probe, atomic `.merging.<ext>` commit, MP4→MKV & subtitle-skip fallback ladder, `.fXXX` / `.part` scanner & repair
- `app/downloader.py` — Strict 1-request-at-a-time `yt-dlp` facade (`concurrent_fragment_downloads=1`, fixed `16 MB` RAM buffer + `noresizebuffer=True`, `10 MB` chunk size, `yt-dlp-ejs` offline solver, browser cookies / `cookies.txt`, MP3 extraction, pre-flight recovery, subtitle-failure fallback)
- `app/queue_manager.py` — Timer-driven sequential queue coordinator, HTTP 429 Smart Recovery auto-pause/auto-resume, exponential retry backoff, polite inter-playlist update delays, crash/restart recovery
- `app/ui/theme.py`, `widgets.py`, `dialogs.py`, `main_window.py` — Single-window dark PySide6 UI with modal dialogs (Settings, History, Playlists, Traffic Log, Repair Unmerged)

---

## 2. Existing Functionality to Preserve

- Strict 1-video-at-a-time, 1-HTTP-request-at-a-time downloading (user explicitly prohibited concurrent downloads)
- Offline JS challenge solver (`yt-dlp-ejs` + Node.js) + `16 MB` fixed RAM buffer + `10 MB` chunk size
- Embedded subtitles inside video container (`mov_text` in MP4, `srt` in MKV) with auto-caption fallback
- Single-pass FFmpeg merge, live `● Merging` progress, atomic verification, MP4→MKV & subtitle-skip fallback, disk-space guard
- Smart Traffic Protection & HTTP 429 auto-pause/auto-resume countdown banner
- SQLite download history + `archive.txt` sync + crash/restart resume
- Browser cookie integration (no password stored)
- Pre-flight recovery & `Repair unmerged` tool
- Standalone portable EXE packaging (`PyInstaller`)

---

## 3. Gaps, Bugs & Audit Findings

### UX / Feature Gaps (Requested in Redesign)
1. **No multi-view sidebar navigation**: Currently a single flat card layout with modal dialogs (`History`, `Playlists`, `Traffic Log`, `Settings`, `Repair`). Commercial desktop utilities (Linear/Raycast/Spotify style) use a clean persistent sidebar switching seamlessly across **Dashboard / Analyze**, **Queue & Active Downloads**, **History**, **Playlists**, **Repair & Traffic**, and **Settings**.
2. **No Playlist Analysis & Video Selection screen**: Pasting a URL currently extracts and immediately queues *all* videos without showing playlist metadata card (title, channel, thumbnail, count, total duration) or letting users select/deselect specific videos before starting.
3. **No real video/playlist thumbnails** in preview/selection rows (must load asynchronously with an in-memory LRU cache and graceful dark placeholder fallback — never blocking UI or spawning aggressive requests).
4. **No dedicated loading skeleton, empty states, completion hero state, or refined error/retry cards** as cohesive workspace views.
5. **No application icon (`.ico`/`.png`), README banner, GitHub social preview, or real `docs/screenshots/` gallery**.

### Repository & Engineering Issues (CRITICAL)
1. **`.gitignore` is missing critical entries** and **`11,486` files are currently tracked in Git**, including:
   - `.venv/` (entire Python virtual environment!)
   - `build/` and `dist/YouTubeDownloader.exe` (96.7 MB binary!)
   - `__pycache__/`, `*.pyc`, `.pytest_cache/`
   - `data/downloader.db`, `data/downloader.db-wal`, `data/downloader.db-shm`, `data/archive.txt`, `data/logs/app.log` (personal local data & history!)
   - Fix: Update `.gitignore` and run `git rm -r --cached` (without deleting local files on disk or rewriting Git history) so future commits contain source, docs, assets, tests, and packaging only.
2. **Missing open-source documentation & templates**: `LICENSE`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SECURITY.md`, `.github/ISSUE_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/workflows/release.yml`.
3. **No Windows installer script**: Currently only portable PyInstaller EXE exists; need Inno Setup script (`packaging/installer.iss`) built in CI (and locally if `ISCC.exe` is available) alongside portable EXE.
4. **Missing tooling noted honestly**:
   - `@google/stitch` CLI is not installed (`StitchMCP` API-key plugin **is** connected and ready — will use `StitchMCP` directly!).
   - `gh` CLI is not installed locally (will inspect Git credential push + CI tag release trigger; won't claim release published unless confirmed).
   - `ISCC.exe` / `makensis.exe` not installed locally (Inno Setup runs on GitHub Actions `windows-latest` runner).

### Security & Privacy Notes
- Zero hardcoded API keys, tokens, or passwords found in `app/`.
- `data/downloader.db` & `data/logs/app.log` must never be committed or uploaded to Stitch.
