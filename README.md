<div align="center">

<img src="assets/banner.png" alt="YouTube Playlist Downloader Banner" width="100%" />

<p align="center">
  <img src="assets/app_icon.png" alt="YouTube Playlist Downloader Logo" width="72" height="72" />
</p>

# YouTube Playlist Downloader

**A modular, offline-first desktop app and headless CLI (`ytpd-cli`) for sequential YouTube playlist downloads, Watch Mode syncing, embedded subtitles, single-pass FFmpeg merging, Smart Recovery, and ultra-low battery usage.**

[![CI](https://img.shields.io/github/actions/workflow/status/shreevv/Youtube-Playlist-Downloader/ci.yml?branch=main&label=CI&style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/shreevv/Youtube-Playlist-Downloader/codeql.yml?branch=main&label=CodeQL&style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/actions/workflows/codeql.yml)
[![Latest Release](https://img.shields.io/github/v/release/shreevv/Youtube-Playlist-Downloader?style=flat-square&color=E11D48)](https://github.com/shreevv/Youtube-Playlist-Downloader/releases)
[![License](https://img.shields.io/github/license/shreevv/Youtube-Playlist-Downloader?style=flat-square&color=94A3B8)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12-38BDF8?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platforms-Win%20%7C%20Linux%20%7C%20macOS-0D0F12?style=flat-square)](#installation)
[![Coverage](https://img.shields.io/badge/core%20coverage-80.7%25-10B981?style=flat-square)](#testing--benchmarks)

[![Stars](https://img.shields.io/github/stars/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/stargazers)
[![Forks](https://img.shields.io/github/forks/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/network/members)
[![Issues](https://img.shields.io/github/issues/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/issues)
[![Pull Requests](https://img.shields.io/github/issues-pr/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/pulls)
[![Last Commit](https://img.shields.io/github/last-commit/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/commits/main)

[**Download Latest Release**](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest) ·
[**Documentation**](docs/index.md) ·
[**Architecture & Design**](docs/architecture.md) ·
[**Report a Bug**](.github/ISSUE_TEMPLATE/bug_report.yml) ·
[**Request a Feature**](.github/ISSUE_TEMPLATE/feature_request.yml) ·
[**v1.2.0 Milestone**](https://github.com/shreevv/Youtube-Playlist-Downloader/milestone/1)

</div>

---

> **Responsible Use:** Use this application only for videos you own or are authorized to download, respecting YouTube's Terms of Service and applicable copyright restrictions. No login system, no cloud server, no telemetry, and no subscription.

---

## Live Workflow Demo

A real walkthrough generated directly from the running PySide6 desktop application (`388 KB`, 7 screens):

<p align="center">
  <img src="assets/demos/workflow_demo.gif" alt="YouTube Playlist Downloader Workflow Demo" width="94%" />
</p>

---

## Architecture

Modular subpackages isolate persistence, extraction, FFmpeg recovery, traffic policy, OS platform adapters, the PySide6 desktop shell, and the headless CLI (`ytpd-cli`):

```mermaid
flowchart LR
    UI["PySide6 UI Shell\n(app/ui/main_window.py + shell/ + views/)"]
    CLI["Headless CLI\n(ytpd-cli · app/cli.py)"]
    QM["QueueManager\n(app/queue/: manager, recovery, sync, workers)"]
    PA["Platform Adapters\n(Win HKCU · Linux XDG · macOS LaunchAgent)"]
    TC["TrafficController\n(app/traffic.py: Classify + Backoff)"]
    DL["DownloadEngine\n(app/engine/: options, postprocess, executor)"]
    MR["MediaRecovery\n(app/recovery/: probe, merger, repair)"]
    DB["SQLite WAL Repositories\n(app/db/: settings, playlist, queue, history)"]

    UI --> QM
    CLI --> DB
    CLI --> DL
    CLI --> MR
    QM --> PA
    QM --> DB
    QM --> TC
    QM --> DL
    DL --> MR
    MR --> DB
```

See [**docs/architecture.md**](docs/architecture.md) for the single-pass FFmpeg merge pipeline, silent `--background` startup sequence, and the merged **Obsidian Precision** design system tokens.

---

## Feature Highlights

| Capability | What You Get |
| :--- | :--- |
| **Obsidian Precision UI** | Modular dark PySide6 shell (`Dashboard`, `Analyze`, `Queue`, `History`, `Playlists`, `Repair`, `Settings`), monochrome vector icons, loading skeletons, empty states, and collapsible Live Log. |
| **Playlist Sync ("Watch Mode")** | Subscribe/track playlists in SQLite so scheduled checks (GUI or `ytpd-cli sync`) politely detect and queue **only newly added videos** without re-downloading history. |
| **Headless CLI (`ytpd-cli`)** | Script or automate downloads via `ytpd-cli status`, `analyze`, `download`, `sync`, and `repair` sharing the exact same engine and SQLite database. |
| **Strict Single-Request Safety** | Downloads **1 video and 1 HTTP request at a time** (`concurrent_fragment_downloads = 1`) with polite `5–10s` delays and offline **`yt-dlp-ejs`** JS challenge solving. |
| **Embedded Subtitles** | Embeds manual captions (with optional auto-generated fallback) directly inside `MP4` (`mov_text`) or `MKV` (`srt`/`ass`) with ISO-639 tags. |
| **Single-Pass FFmpeg Merging** | Stream-copy mux (`-c:v copy -c:a copy`) with live progress, atomic `.merging.<ext>` commit, `ffmpeg -i` probe verification, `MP4 → MKV` fallback, and one-click **Repair Unmerged**. |
| **Smart Traffic Protection** | Classifies HTTP `429`, bot checks, `403`, `5xx`, throttling, unavailable videos, missing FFmpeg, and low disk space; auto-pauses with a live countdown banner and recovers cleanly. |
| **Ultra-Low Battery & Cross-Platform Startup** | Single-shot adaptive scheduler (`0` idle wakeups), hidden UI signal suppression, `10s`/`15s` SQLite write throttling, OS adapters for Windows (`HKCU Run` + `VERSIONINFO` + Task Manager identity), Linux (`XDG` autostart), and macOS (`LaunchAgents`). |

---

## Screenshots

| Main Dashboard | Playlist Analysis & Selection |
| :---: | :---: |
| ![Main Dashboard](docs/screenshots/01_dashboard.png) | ![Playlist Analysis](docs/screenshots/02_playlist_analysis.png) |
| **Video Selection & Filtering** | **Active Queue & Smart Recovery** |
| ![Video Selection](docs/screenshots/03_video_selection.png) | ![Active Queue](docs/screenshots/04_active_queue.png) |
| **Download Completion** | **SQLite Download History** |
| ![Download Completion](docs/screenshots/05_completion.png) | ![Download History](docs/screenshots/06_history.png) |

<p align="center">
  <img src="docs/screenshots/07_settings.png" alt="Settings — Subtitles, Performance, Traffic & Power" width="88%" />
</p>

---

## Installation

### Releases (Windows, Linux & macOS)
Download prebuilt binaries, SPDX 2.3 SBOM, and `SHA256SUMS.txt` from the [**Latest Release**](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest):

- **Windows (Recommended):** `YouTubeDownloader-Setup-*.exe` (Inno Setup installer)
- **Windows (Portable):** `YouTubeDownloader-Portable-Windows-x64.zip` or `YouTubeDownloader.exe`
- **Linux (Matrix CI on `v*` tags):** `YouTubeDownloader-Linux-x86_64.AppImage` (or `.tar.gz` fallback)
- **macOS (Matrix CI on `v*` tags):** `YouTubeDownloader-macOS.dmg`

### Package Manager Manifests (Windows)
Verified in-repo manifests for `v1.1.0` (with exact release SHA-256 hashes; pending upstream community repo submission):
- **WinGet:** [`packaging/winget/`](packaging/winget/) (`winget install --manifest packaging\winget`)
- **Scoop:** [`packaging/scoop/youtube-playlist-downloader.json`](packaging/scoop/youtube-playlist-downloader.json) (`scoop install .\packaging\scoop\youtube-playlist-downloader.json`)

### Verify Binary Integrity (SHA-256)
```powershell
Get-FileHash .\YouTubeDownloader.exe -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
```

### Run From Source / Install `ytpd-cli`
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .

# Desktop GUI (or double-click run.bat on Windows)
.\.venv\Scripts\python.exe main.py

# Headless CLI (Watch Mode, scripting, repair)
ytpd-cli status --json
ytpd-cli analyze "https://www.youtube.com/playlist?list=PL..." --json
ytpd-cli sync --dry-run
ytpd-cli sync --download
ytpd-cli repair "C:\Downloads\YouTube Downloader" --apply
```

---

## Testing & Benchmarks

CI enforces **`ruff check .`**, **`pytest --cov=app --cov-fail-under=80`**, SPDX 2.3 SBOM generation, and **`mkdocs build --strict`** on every push and pull request.

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -v --cov=app --cov-report=term-missing --cov-fail-under=80
.\.venv\Scripts\python.exe packaging\benchmark.py
.\.venv\Scripts\python.exe packaging\generate_sbom.py --output build\sbom.spdx.json
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

Measured locally on Windows 11 (`Python 3.12.10`, `50` tests passing, core `app/` excluding `app/ui/*`):

| Metric | Measured Result |
| :--- | :--- |
| Automated pytest suite | `50 passed` (`9.85 s`) |
| Core code coverage (`app/`, excl. `app/ui/*`) | **`80.7%`** (`db/` `90–100%`, `traffic.py` `94.9%`, `models.py` `95.8%`, `cli.py` `90.4%`) |
| Qt headless bootstrap time | `11.9 ms` |
| SQLite WAL insert (`500`-video playlist) | `24.6 ms` |
| SQLite WAL ordered query (`500` items) | `20.7 ms` |
| Python heap for `500` queued items (current / peak) | **`751 KB / 906 KB`** |
| Traffic error classification (`5,000` calls) | `25.4 ms` |
| Idle scheduler wakeups | **`0 / sec`** |
| Cold `--background` exit latency (empty queue) | `4.38 s` (`code 0`, `0` lingering processes) |
| Download concurrency policy | `1 video / 1 HTTP request` (safe by design) |

---

## Project Structure

```text
├── .github/
│   ├── ISSUE_TEMPLATE/      # YAML bug report & feature request forms + config.yml
│   ├── workflows/           # ci.yml (>=80% cov), codeql.yml, docs.yml, release.yml (Win/Linux/macOS)
│   ├── dependabot.yml       # Weekly pip & GitHub Actions updates
│   └── PULL_REQUEST_TEMPLATE.md
├── app/
│   ├── db/                  # Connection/migrations + Settings, Playlist, Queue & History repos
│   ├── engine/              # Types, options/tools, deferred postprocess & DownloadEngine
│   ├── recovery/            # Probe, single-pass FFmpeg merger & unmerged stream repair
│   ├── queue/               # Workers, RecoveryPolicyMixin, PlaylistSyncMixin & QueueManager
│   ├── ui/
│   │   ├── shell/           # PagesBuilderMixin, AnalysisMixin & QueuePresentationMixin
│   │   ├── views/           # settings_view, history_view, playlists_view, repair_view
│   │   └── main_window.py   # Compact Obsidian Precision shell (332 lines)
│   ├── cli.py               # Headless ytpd-cli entry point
│   ├── platform_adapter.py  # Windows / Linux / macOS startup & power adapters
│   ├── power_startup.py     # Cross-platform startup registration & SingleInstanceGuard IPC
│   ├── traffic.py           # Error classifier, backoff & throttle detector
│   ├── thumbnails.py        # Sequential LRU thumbnail loader
│   ├── models.py            # Dataclasses, enums & validated AppSettings
│   ├── config.py            # Portable paths, --data-dir & rotating logs
│   └── main.py              # GUI & silent --background entry point
├── assets/                  # App icon (.svg/.png/.ico), banner, social preview & workflow_demo.gif
├── docs/                    # MkDocs Material site (architecture & design system, FAQ, roadmap)
├── packaging/
│   ├── scoop/               # Verified Scoop manifest (v1.1.0 SHA-256)
│   ├── winget/              # Verified WinGet manifests (v1.1.0 SHA-256)
│   └── PyInstaller spec, version_info.txt, Inno Setup, SBOM, benchmark & GIF scripts
├── tests/                   # conftest.py + unit, failure-mode, CLI, adapter & GUI tests (50 tests)
├── CITATION.cff             # Academic / technical citation metadata
├── CODE_OF_CONDUCT.md       # Contributor Covenant v2.1
├── CONTRIBUTING.md          # Development & PR guidelines
├── LICENSE                  # MIT License
├── MAINTAINERS.md           # Governance & review process
├── SECURITY.md              # Vulnerability disclosure & privacy model
├── SUPPORT.md               # Support channels & reporting tips
├── THIRD_PARTY_NOTICES.md   # Runtime & build dependency licenses
├── mkdocs.yml               # Documentation site config
└── pyproject.toml           # Metadata, ytpd-cli script, Ruff, pytest & coverage config
```

---

## Roadmap

Active planned work is tracked directly in GitHub under the [**`v1.2.0` Milestone**](https://github.com/shreevv/Youtube-Playlist-Downloader/milestone/1) (Issues `#15`–`#18`): audio normalization & FFmpeg presets, JSON queue snapshots, opt-in Windows toast notifications, and code signing / i18n.

---

## Security, Supply Chain & Citation

- **Security:** [SECURITY.md](SECURITY.md) — 100% offline, zero password storage, `shell=False` FFmpeg calls, CodeQL, Dependabot, secret scanning & push protection.
- **SBOM & Third-Party Licenses:** `python packaging/generate_sbom.py` · [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
- **Community & Governance:** [SUPPORT.md](SUPPORT.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [MAINTAINERS.md](MAINTAINERS.md)
- **Citation & License:** [CITATION.cff](CITATION.cff) · [MIT License](LICENSE)
