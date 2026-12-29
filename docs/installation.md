# Installation

## System Requirements

- **Operating System:** Windows 10 or Windows 11 (64-bit)
- **Bundled Components:** FFmpeg (`imageio-ffmpeg`) and offline `yt-dlp-ejs` challenge solver scripts are included in release binaries.
- **Optional:** Node.js (`v22+`) enables local offline execution of YouTube JS challenge scripts.

## Option 1 — Windows Installer (Recommended)

1. Download `YouTubeDownloader-Setup-*.exe` from the [Latest Release](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest).
2. Run the installer and follow the setup wizard (creates a Start Menu shortcut and optional Desktop shortcut).
3. Launch **YouTube Playlist Downloader**.

## Option 2 — Portable ZIP, Linux AppImage & macOS `.dmg`

1. Download **`YouTubeDownloader-Portable-Windows-x64.zip`** (or `YouTubeDownloader.exe`), **`YouTubeDownloader-Linux-x86_64.AppImage`**, or **`YouTubeDownloader-macOS.dmg`** from the [Latest Release](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest).
2. On Windows, extract to any writable folder and double-click `YouTubeDownloader.exe`. Local state stays beside the EXE under `data\` (or `%LOCALAPPDATA%\YouTubePlaylistDownloader` if read-only).

## Option 3 — Windows Package Manager Manifests (In-Repo)

Verified manifests for `v1.1.0` are provided in the repository (pending upstream community bucket/repo submission):

```powershell
# WinGet (local manifest)
winget install --manifest packaging\winget

# Scoop (local manifest)
scoop install .\packaging\scoop\youtube-playlist-downloader.json
```

## Headless CLI (`ytpd-cli`)

Install editable from source to access `ytpd-cli`:

```powershell
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
ytpd-cli status --json
ytpd-cli sync --dry-run
```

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
