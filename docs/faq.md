# FAQ & Troubleshooting

## Rate Limits & Errors

### `HTTP 429 (Too Many Requests)`
Wait for the Smart Recovery countdown to finish instead of restarting rapidly. Keep strict single-request mode active and consider increasing inter-video delays (`8–15s`) in **Settings → Traffic Protection**.

### `Sign in to confirm you're not a bot`
Open **Settings → Cookies & FFmpeg**, select your browser (close it first if locked on Windows) or point to a Netscape `cookies.txt` file, then resume. Your password is never requested or stored.

### `n challenge solving failed` / Slow speed (2–3 MB/s)
Release builds bundle `yt-dlp-ejs` for offline JS challenge solving. Ensure Node.js (`v22+`) is installed on `PATH` so `yt-dlp` can execute the solver locally without remote downloads.

## Merging & Recovery

### A previous download got stuck at 99%
Open **Repair** from the left sidebar, pick your download folder, click **Scan folder**, and merge any complete `.fXXX` video/audio pairs cleanly without re-downloading. Incomplete `.part` files are left untouched.

### MP4 subtitle or codec error
Keep **Auto-fallback to MKV** enabled in **Settings → Subtitles & Performance** so video, audio, and subtitles are always preserved intact.

## Task Manager, Startup & Battery

### Why does it stay listed in Task Manager → Startup apps when nothing is queued?
When **Silently resume unfinished/errored downloads on Windows restart** is enabled, the per-user `HKCU\...\Run` entry stays visible so you can inspect or disable it directly in Windows Task Manager. On restart, if there is nothing unfinished, `--background` **closes immediately (`code=0`)** and uses zero background resources.

### Why did earlier Python launches show up as `Python` in Task Manager?
Running `.py` scripts via `pythonw.exe` displays Python's own EXE metadata in Windows Task Manager. Version `1.1.0+` embeds Windows `VERSIONINFO` (`packaging/version_info.txt`) and `SetCurrentProcessExplicitAppUserModelID` into `YouTubeDownloader.exe`, and `run.bat` launches `dist\YouTubeDownloader.exe --data-dir data` when built — so **Processes** (CPU/RAM), **Details**, and **Startup apps** all show **YouTube Playlist Downloader**.

### How do I verify I'm running the latest instance if a silent download is active?
Launching the app normally sends a `"SHOW\n"` command over `SingleInstanceGuard` local IPC, surfacing the existing instance's GUI without starting a duplicate download process.
