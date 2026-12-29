# Configuration

All configuration is persisted locally in SQLite (`data\downloader.db`) and managed through **Settings** in the sidebar.

## Paths & Quality

| Setting | Default | Notes |
| :--- | :--- | :--- |
| Download directory | `~/Downloads/YouTube Downloader` | Subfolder created per playlist when enabled. |
| Archive file | `data/archive.txt` | Bidirectionally synced with SQLite to prevent duplicate downloads. |
| Quality preset | `1080p` / `Best Available` | Supports `4K`, `2K`, `1080p`, `720p`, `480p`, `Best`, and `MP3 Audio`. |
| Output container | `mp4` | Automatic fallback to `mkv` preserves subtitles and streams if MP4 muxing fails. |
| Output template | `%(playlist_index)03d - %(title)s.%(ext)s` | Preserves original playlist ordering cleanly on Windows. |

## Subtitles & Performance

| Setting | Default | Notes |
| :--- | :--- | :--- |
| Embed subtitles | Enabled | `mov_text` in MP4; `srt`/`ass` in MKV with ISO-639 language tags. |
| Subtitle languages | `en` | Accepts comma-separated codes (`en,hi,es`) or `all`. |
| Auto-generated fallback | Enabled | Falls back to auto captions only when manual subtitles are unavailable. |
| Single-stream RAM buffer | `16 MB` | Fixed `buffersize` + `noresizebuffer` (`1–128 MB`), zero multi-connection scraping. |
| JS throttling solver | Offline `yt-dlp-ejs` | Uses local Node.js when available; no remote GitHub script fetches. |

## Smart Traffic Protection

| Setting | Default | Notes |
| :--- | :--- | :--- |
| Strict sequential mode | Always `1` | Strictly 1 video and 1 HTTP request at a time (`concurrent_fragment_downloads = 1`). |
| Inter-video delay | `5–10 s` | Random polite pause between videos. |
| Max retries | `4` | Progressive exponential backoff on transient failures. |
| HTTP 429 auto-pause | `180 s` | Pauses queue automatically with live Smart Recovery countdown banner. |
| Max 429 auto-resumes | `5` | Stops safely after repeated restrictions to protect your IP/session. |

## Cookies & FFmpeg

- **Cookie source:** `None`, local browser (`Chrome`, `Edge`, `Firefox`, `Brave`, `Opera`, `Chromium`), or Netscape `cookies.txt`. Passwords are never requested or stored.
- **FFmpeg path:** Leave empty to use the bundled `imageio-ffmpeg` binary automatically, or specify a custom `ffmpeg.exe`.

## Power & Updates

| Setting | Default | Notes |
| :--- | :--- | :--- |
| Silent auto-resume on Windows restart | Enabled | Keeps `HKCU\...\Run\YouTubePlaylistDownloader` listed in Task Manager → Startup apps; exits immediately if nothing needs downloading. |
| Network settle delay on boot | `15 s` | Waits for Wi-Fi / LAN reconnection before resuming silently (`0–180 s`). |
| Battery saver mode | Enabled | Lowers process priority (`BELOW_NORMAL_PRIORITY_CLASS`) and reduces SQLite progress writes on battery. |
| Progress save interval | `10 s` (`15 s` on battery) | Always flushes immediately at `>= 99%` and state transitions. |
| Tracked playlist auto-updates | Disabled (`60 min`) | Disabled automatically during silent `--background` runs. |

## CLI Flags

| Flag | Purpose |
| :--- | :--- |
| `--background` | Starts without creating `MainWindow`, auto-resumes unfinished/paused/retryable items, and exits immediately once idle or blocked. |
| `--data-dir <path>` | Overrides the writable data folder (used by `run.bat` so `dist\YouTubeDownloader.exe` reads the repo's `data\downloader.db`). |
