# Installation

## System Requirements

- **Operating System:** Windows 10 or Windows 11 (64-bit)
- **Bundled Components:** FFmpeg (`imageio-ffmpeg`) and offline `yt-dlp-ejs` challenge solver scripts are included in release binaries.
- **Optional:** Node.js (`v22+`) enables local offline execution of YouTube JS challenge scripts.

## Option 1 — Windows Installer (Recommended)

1. Download `YouTubeDownloader-Setup-*.exe` from the [Latest Release](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest).
2. Run the installer and follow the setup wizard (creates a Start Menu shortcut and optional Desktop shortcut).
3. Launch **YouTube Playlist Downloader**.

## Option 2 — Portable ZIP or Standalone EXE

1. Download `YouTubeDownloader-Portable-Windows-x64.zip` (or `YouTubeDownloader.exe`) from the [Latest Release](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest).
2. Extract or place the executable in any writable folder.
3. Double-click `YouTubeDownloader.exe`. Local state (`downloader.db`, `archive.txt`, logs) is stored beside the EXE under `data\`, or in `%LOCALAPPDATA%\YouTubePlaylistDownloader` if the directory is read-only.

## Verifying Release Checksums

Download `SHA256SUMS.txt` alongside your release asset and verify in PowerShell:

```powershell
Get-FileHash .\YouTubeDownloader.exe -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
```

An SPDX 2.3 Software Bill of Materials (`sbom.spdx.json`) is attached to every automated release.

## Option 3 — Running From Source

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
```

Or double-click `run.bat`, which launches `dist\YouTubeDownloader.exe --data-dir data` when built (so Task Manager displays **YouTube Playlist Downloader** while preserving your local `data\` database), falling back to `.venv\Scripts\pythonw.exe main.py`.
