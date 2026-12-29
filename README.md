<div align="center">

<img src="assets/banner.png" alt="YouTube Playlist Downloader Banner" width="100%" />

<p align="center">
  <img src="assets/app_icon.png" alt="YouTube Playlist Downloader Logo" width="72" height="72" />
</p>

# YouTube Playlist Downloader

**A fast, offline-first Windows desktop application for sequential YouTube playlist downloads, embedded subtitles, single-pass FFmpeg merging, Smart Recovery, and ultra-low battery usage.**

[![CI](https://img.shields.io/github/actions/workflow/status/shreevv/Youtube-Playlist-Downloader/ci.yml?branch=main&label=CI&style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/actions/workflows/ci.yml)
[![CodeQL](https://img.shields.io/github/actions/workflow/status/shreevv/Youtube-Playlist-Downloader/codeql.yml?branch=main&label=CodeQL&style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/actions/workflows/codeql.yml)
[![Latest Release](https://img.shields.io/github/v/release/shreevv/Youtube-Playlist-Downloader?style=flat-square&color=E11D48)](https://github.com/shreevv/Youtube-Playlist-Downloader/releases)
[![License](https://img.shields.io/github/license/shreevv/Youtube-Playlist-Downloader?style=flat-square&color=94A3B8)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12-38BDF8?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011%20x64-0D0F12?style=flat-square)](#system-requirements)
[![Coverage](https://img.shields.io/badge/core%20coverage-62.9%25-10B981?style=flat-square)](#testing--benchmarks)

[![Stars](https://img.shields.io/github/stars/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/stargazers)
[![Forks](https://img.shields.io/github/forks/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/network/members)
[![Issues](https://img.shields.io/github/issues/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/issues)
[![Pull Requests](https://img.shields.io/github/issues-pr/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/pulls)
[![Last Commit](https://img.shields.io/github/last-commit/shreevv/Youtube-Playlist-Downloader?style=flat-square)](https://github.com/shreevv/Youtube-Playlist-Downloader/commits/main)

[**Download Installer / Portable EXE**](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest) ·
[**Documentation**](docs/index.md) ·
[**Architecture**](docs/architecture.md) ·
[**Report a Bug**](.github/ISSUE_TEMPLATE/bug_report.yml) ·
[**Request a Feature**](.github/ISSUE_TEMPLATE/feature_request.yml) ·
[**Roadmap**](docs/roadmap.md)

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

## Feature Highlights

| Capability | What You Get |
| :--- | :--- |
| **Obsidian Precision UI** | Clean dark PySide6 desktop shell (`Dashboard`, `Analyze`, `Queue`, `History`, `Playlists`, `Repair`, `Settings`), monochrome vector icons, loading skeletons, empty states, and collapsible Live Log. |
| **Playlist Analysis & Selection** | Preview playlist thumbnail, channel, video count, and total duration; filter titles, select/deselect items, skip completed videos, and keep original playlist order (`001 - Title [id].mp4`). |
| **Strict Single-Request Safety** | Downloads **1 video and 1 HTTP request at a time** (`concurrent_fragment_downloads = 1`) with polite `5–10s` delays and offline **`yt-dlp-ejs`** JS challenge solving. |
| **Embedded Subtitles** | Downloads manual captions (with optional auto-generated fallback) in `en`, `en,hi,es`, or `all`, embedding them directly inside `MP4` (`mov_text`) or `MKV` (`srt`/`ass`). |
| **Single-Pass FFmpeg Merging** | Stream-copy mux (`-c:v copy -c:a copy`) with live merge progress, atomic `.merging.<ext>` commit, `ffmpeg -i` integrity verification, `MP4 → MKV` fallback, and one-click **Repair Unmerged**. |
| **Smart Traffic Protection** | Classifies HTTP `429`, bot checks, `403`, `5xx`, throttling, unavailable videos, missing FFmpeg, and low disk space; auto-pauses with a live countdown banner and resumes safely. |
| **Ultra-Low Battery & Silent Boot Resume** | Single-shot deadline scheduler (`0` idle wakeups), hidden UI signal suppression, `10s`/`15s` SQLite write throttling, `BELOW_NORMAL` priority, silent `--background` resume that exits immediately when idle, and native Windows `VERSIONINFO` + persistent **Task Manager → Startup apps** entry. |
| **Offline Persistence & Cookies** | Local SQLite WAL history + CSV export bidirectionally synced with `archive.txt`, crash recovery, tracked playlist updates, and optional local browser cookies / `cookies.txt`. |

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

### Option 1 — Windows Installer (Recommended)
1. Download **`YouTubeDownloader-Setup-*.exe`** from the [**Latest Release**](https://github.com/shreevv/Youtube-Playlist-Downloader/releases/latest).
2. Run the setup wizard (Start Menu entry and optional desktop shortcut).
3. Launch **YouTube Playlist Downloader**.

### Option 2 — Portable ZIP or Standalone EXE
1. Download **`YouTubeDownloader-Portable-Windows-x64.zip`** (includes README, license, third-party notices & SPDX SBOM) or **`YouTubeDownloader.exe`**.
2. Extract to any writable folder and run `YouTubeDownloader.exe`. Local state (`downloader.db`, `archive.txt`, logs) stays beside the EXE inside `data\`.

### Verify Binary Integrity (SHA-256)
Automated releases attach `SHA256SUMS.txt` and `sbom.spdx.json`:
```powershell
Get-FileHash .\YouTubeDownloader.exe -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
```

### Option 3 — Run From Source
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe main.py
```
> On Windows, `run.bat` launches `dist\YouTubeDownloader.exe --data-dir data` when built so Task Manager displays **YouTube Playlist Downloader** while preserving your local `data\` database (falling back to `.venv\Scripts\pythonw.exe main.py`).

### System Requirements
- Windows 10 or Windows 11 (64-bit)
- FFmpeg (`imageio-ffmpeg`) and offline `yt-dlp-ejs` challenge solver scripts are **bundled**.
- Node.js (`v22+`, optional) enables local offline execution of YouTube JS challenge scripts.

---

## Quick Usage

1. **Paste a URL** in **Dashboard** (`Ctrl+L`) and click **Analyze**.
2. **Preview & Select** videos using search, checkboxes, **Select all**, or **Skip completed**.
3. **Choose Quality** (`4K`, `2K`, `1080p`, `720p`, `480p`, `Best`, or `MP3 Audio`) and subtitle / traffic / power options in **Settings**.
4. **Download & Monitor** sequentially inside **Queue** (with **Retry failed**, **Resume now**, and **Live log**).
5. **Recover Leftovers** anytime in **Repair** by scanning a folder for unmerged `.fXXX` pairs.

See the full [**Configuration Reference**](docs/configuration.md) and [**FAQ & Troubleshooting**](docs/faq.md) for details.

---

## Architecture

```mermaid
flowchart LR
    UI["PySide6 Desktop Shell\n(Obsidian Precision)"]
    TH["ThumbnailLoader\n(1-req LRU + Disk Cache)"]
    QM["QueueManager\n(Single-Shot Adaptive Timer)"]
    PS["power_startup.py\n(Priority + HKCU Run + IPC)"]
    TR["Smart Traffic Protection\n(Error Classifier + Backoff)"]
    DL["DownloadEngine\n(yt-dlp + yt-dlp-ejs + 16 MB Buffer)"]
    MR["media_recovery.py\n(Single-Pass FFmpeg + Verify)"]
    DB["SQLite WAL DB\n+ archive.txt Sync"]

    UI --> QM
    UI --> TH
    QM --> PS
    QM --> DB
    QM --> TR
    QM --> DL
    DL --> MR
    MR --> DB
```

More diagrams (single-pass merge pipeline & silent `--background` lifecycle) are available in [**docs/architecture.md**](docs/architecture.md).

---

## Testing & Benchmarks

Run the full automated suite, linter, coverage report, SBOM generator, and offline micro-benchmark locally:

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -v --cov=app --cov-report=term-missing
.\.venv\Scripts\python.exe packaging\benchmark.py
.\.venv\Scripts\python.exe packaging\generate_sbom.py --output build\sbom.spdx.json
.\.venv\Scripts\python.exe -m mkdocs build --strict
```

Measured locally on Windows 11 (`Python 3.12.10`, `26` tests passing, core `app/` excluding `app/ui/*`):

| Metric | Measured Result |
| :--- | :--- |
| Automated pytest suite | `26 passed` (`6.87 s`) |
| Core code coverage (`app/`, excl. `app/ui/*`) | `62.9%` (`models.py` `95.8%`, `traffic.py` `89.9%`, `database.py` `79.8%`, `media_recovery.py` `78.2%`) |
| SQLite WAL insert (500-video playlist) | `9.9 ms` |
| SQLite WAL ordered query (500 items) | `11.6 ms` |
| Traffic error classification (5,000 calls) | `22.5 ms` |
| Idle scheduler wakeups | `0 / sec` |
| Cold `--background` exit latency (empty queue) | `4.38 s` (`code 0`, `0` lingering processes) |

---

## Technology Stack

| Layer | Technology |
| :--- | :--- |
| Language & Runtime | Python `3.12` |
| Desktop Interface | `PySide6` (`6.12.1`) + monochrome SVG vector icons |
| Design System | Google Stitch (`Obsidian Precision`, [DESIGN.md](DESIGN.md)) |
| Download Engine | `yt-dlp` (`2026.12.12`) + `yt-dlp-ejs` (`0.9.0`) |
| Media Processing | FFmpeg (`imageio-ffmpeg 0.8.2`, single-pass stream copy) |
| Persistence | SQLite 3 (WAL mode) + `archive.txt` sync |
| Quality & Security | `pytest`, `pytest-cov`, `ruff`, CodeQL, Dependabot, SPDX 2.3 SBOM |
| Documentation | MkDocs Material (`.github/workflows/docs.yml`) |
| Packaging & Releases | `PyInstaller` (`6.22.3`), Inno Setup, Portable ZIP, SHA-256 checksums |

---

## Project Structure

```text
├── .github/
│   ├── ISSUE_TEMPLATE/      # YAML bug report & feature request forms + config.yml
│   ├── workflows/           # ci.yml, codeql.yml, docs.yml, release.yml
│   ├── dependabot.yml       # Weekly pip & GitHub Actions update checks
│   └── PULL_REQUEST_TEMPLATE.md
├── app/                     # Core downloader, SQLite DB, recovery, power/startup & PySide6 UI
├── assets/
│   ├── demos/               # Real app workflow_demo.gif (388 KB)
│   └── app_icon.*, banner.png, social_preview.png
├── docs/                    # MkDocs Material site + genuine app screenshots/
├── packaging/               # PyInstaller spec, version_info.txt, Inno Setup, SBOM & GIF scripts
├── tests/                   # Unit, FFmpeg integration, startup & GUI QA tests
├── .editorconfig            # Consistent editor formatting
├── .gitattributes           # Cross-platform line-ending & binary rules
├── .pre-commit-config.yaml  # Hygiene & Ruff pre-commit hooks
├── CITATION.cff             # Academic / technical citation metadata
├── CODE_OF_CONDUCT.md       # Contributor Covenant v2.1
├── CONTRIBUTING.md          # Development & PR guidelines
├── LICENSE                  # MIT License
├── MAINTAINERS.md           # Maintainers & governance
├── SECURITY.md              # Vulnerability disclosure & privacy model
├── SUPPORT.md               # Support channels & reporting tips
├── THIRD_PARTY_NOTICES.md   # Runtime & build dependency licenses
├── mkdocs.yml               # Documentation site configuration
└── pyproject.toml           # Project metadata, Ruff, pytest & coverage config
```

---

## Roadmap

- [x] **v1.0.0** — Obsidian Precision redesign, playlist analysis/selection, single-request safe mode, `yt-dlp-ejs`, single-pass FFmpeg merging, embedded subtitles, Smart Recovery, Repair Unmerged.
- [x] **v1.1.0** — Ultra-low battery scheduler, silent `--background` startup resume, embedded Windows `VERSIONINFO`, persistent Task Manager Startup apps entry, `--data-dir` support, CI, CodeQL, Dependabot, SBOM, SHA-256 checksums, demo GIF & MkDocs site.
- [ ] Optional audio-only normalization presets, JSON queue export/import, opt-in Windows toast alerts, code signing, and community localization (`i18n`).

See [**docs/roadmap.md**](docs/roadmap.md) for details.

---

## Security, Supply Chain & Governance

- **Security & Privacy:** See [SECURITY.md](SECURITY.md) — 100% offline, zero password storage, safe `shell=False` FFmpeg calls, CodeQL static analysis, and weekly Dependabot checks.
- **SBOM & Third-Party Licenses:** Generate locally via `python packaging/generate_sbom.py` or download `sbom.spdx.json` from any release. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Support & Contributing:** [SUPPORT.md](SUPPORT.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [MAINTAINERS.md](MAINTAINERS.md)

---

## Citation & License

If you reference this project in research or technical documentation, use GitHub's **Cite this repository** button powered by [CITATION.cff](CITATION.cff).

Released under the [MIT License](LICENSE). Built with [`yt-dlp`](https://github.com/yt-dlp/yt-dlp), [`yt-dlp-ejs`](https://github.com/yt-dlp/ejs), [`PySide6`](https://pyside.org), and [`FFmpeg`](https://ffmpeg.org) via [`imageio-ffmpeg`](https://github.com/imageio/imageio-ffmpeg).
