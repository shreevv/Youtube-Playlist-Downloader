# Changelog

All notable changes to **YouTube Playlist Downloader** are documented in this file.

## [1.1.0] - 2026-12-29

### Added
- **Ultra-battery-efficient event-driven scheduler:** Replaced the perpetual 1-second polling timer with single-shot deadline wakeups (`0` wakeups when idle/paused; 1 exact wakeup across entire cooldowns in background mode).
- **UI visibility gating & write throttling:** Pauses progress redraw signals while hidden/minimized or running headless; throttles SQLite progress commits to every `10s` (`15s` on battery power) and lowers Windows process priority (`BELOW_NORMAL_PRIORITY_CLASS`) on battery / in background mode.
- **Silent Windows startup auto-resume (`--background`):** Dynamically registers per-user `HKCU\...\Run` **only** when unfinished, paused, or retryable failed downloads remain (removes it automatically when idle/complete). On restart, waits `15s` for Wi-Fi, automatically executes Resume with zero visible window/popups, exits immediately if no work remains or if blocked by non-recoverable errors (bot check / FFmpeg / low disk).
- **Single-instance IPC (`QLocalServer`):** Prevents duplicate background processes; launching the app normally while a silent download runs brings up the existing instance's GUI cleanly.
- **Settings → Power & Updates:** Added controls for silent startup auto-resume, network settle delay, battery saver mode, and SQLite progress save interval.

## [1.0.0] - 2026-12-27

### Added
- Complete desktop redesign guided by Google Stitch (`DESIGN.md`) with persistent sidebar navigation: **Dashboard**, **Analyze**, **Queue**, **History**, **Playlists**, **Repair**, and **Settings**.
- **Playlist Analysis & Video Selection** screen with playlist cover thumbnail, channel/uploader metadata, video count, total duration, search filter, Select All / Clear / Skip Completed controls, and per-video thumbnails loaded sequentially with LRU + disk caching.
- **Strict single-request mode** (`concurrent_fragment_downloads = 1`, fixed `16 MB` RAM buffer + `noresizebuffer`, `10 MB` single-stream chunk size, polite delays between videos and playlist update checks).
- **Offline JS challenge solver** (`yt-dlp-ejs 0.9.0` bundled with local Node.js runtime detection) resolving YouTube `n`-challenges without remote GitHub fetches.
- **Single-pass FFmpeg merging & embedded subtitles** (`mov_text` in MP4, `srt`/`ass` in MKV) with live `● Merging` progress, atomic `.merging.<ext>` commit, `ffmpeg -i` integrity verification (zero `ffprobe` dependency), MP4→MKV & subtitle-skip fallbacks, disk-space pre-check, and Windows `MAX_PATH` title capping.
- **One-click Repair Unmerged tool** for rescuing leftover `.fXXX` video/audio + subtitle files from interrupted downloads while safely preserving incomplete `.part` files.
- **Smart Traffic Protection & Smart Recovery** classifying HTTP `429`, bot checks, HTTP `403`, HTTP `5xx`, throttling, unavailable videos, missing FFmpeg, low disk space, and network timeouts with auto-pause/auto-resume countdowns.
- **Branding & Packaging:** Custom vector app icon (`.ico`/`.png`/`.svg`), README banner, social preview, Inno Setup Windows installer script (`packaging/installer.iss`), PyInstaller EXE packaging, and GitHub Actions release workflow (`.github/workflows/release.yml`).
- **Open-source docs & templates:** `LICENSE` (MIT), `CONTRIBUTING.md`, `SECURITY.md`, issue templates, PR template, and clean `.gitignore`.
