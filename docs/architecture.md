# Architecture & Design System

YouTube Playlist Downloader is structured as a modular, offline-first PySide6 desktop application backed by focused subpackages, clean OS platform adapters, and a headless CLI (`ytpd-cli`) sharing the exact same core engine and SQLite database.

## High-Level Component Flow

```mermaid
flowchart LR
    UI["PySide6 UI Shell\n(app/ui/main_window.py + shell/ + views/)"]
    CLI["Headless CLI\n(ytpd-cli · app/cli.py)"]
    QM["QueueManager\n(app/queue/: manager, recovery, sync, workers)"]
    PA["Platform Adapters\n(app/platform_adapter.py: Win / Linux / macOS)"]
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

## Module Layout

| Package | Responsibility |
| :--- | :--- |
| `app/db/` | `DatabaseConnection` (WAL + migrations), `SettingsRepository`, `PlaylistRepository` (Watch Mode), `QueueRepository`, `HistoryRepository` (`archive.txt` sync + traffic events), and `Database` facade. |
| `app/engine/` | `types.py` (exceptions/results), `options.py` (FFmpeg/Node/`yt-dlp-ejs`, URL/format/cookie/template builders), `postprocess.py` (deferred merge hook + subtitle discovery), and `executor.py` (`DownloadEngine`). |
| `app/recovery/` | `probe.py` (ISO-639 tags, disk check, `ffmpeg -i` probe, atomic replace), `merger.py` (single-pass copy mux + fallback ladder), and `repair.py` (`.fXXX` scanner & repair). |
| `app/queue/` | `workers.py` (`QThread` adapters), `recovery.py` (`RecoveryPolicyMixin`), `sync.py` (`PlaylistSyncMixin` — Watch Mode), and `manager.py` (`QueueManager`). |
| `app/ui/views/` | Focused secondary views: `settings_view.py`, `history_view.py`, `playlists_view.py`, `repair_view.py`, `common.py`. |
| `app/ui/shell/` | `pages.py` (Dashboard/Analyze/Queue builders), `analysis.py` (URL analysis & selection), and `queue_presentation.py` (progress, filtering, list sync) backing compact `app/ui/main_window.py`. |
| `app/platform_adapter.py` | OS-isolated `WindowsStartupAdapter` (`HKCU Run`, `kernel32`, `shell32`), `LinuxStartupAdapter` (XDG `.desktop`), and `MacOSStartupAdapter` (`LaunchAgents` plist). |
| `app/cli.py` | Headless `ytpd-cli` (`status`, `analyze`, `download`, `sync`, `repair`) reusing `app/db`, `app/engine`, and `app/recovery`. |

## Single-Pass Merge & Verification Pipeline

```mermaid
flowchart TD
    A["Separate video + audio + subtitle streams downloaded"] --> B["Disk-space pre-check"]
    B --> C["Single-pass FFmpeg copy mux\n(-c:v copy -c:a copy -> .merging.ext)"]
    C --> D{"ffmpeg -i verification OK?"}
    D -- Yes --> E["Atomic replace with Windows lock retries"]
    E --> F["Remove intermediates & write archive.txt"]
    D -- No --> G["Fallback: MKV + subtitles"]
    G --> H{"Verified?"}
    H -- Yes --> E
    H -- No --> I["Fallback: Video + audio only (no subtitles)"]
```

## Silent Startup & Battery-Efficient Lifecycle

```mermaid
sequenceDiagram
    participant OS as OS Startup (HKCU Run / XDG / LaunchAgent)
    participant App as YouTubeDownloader --background
    participant DB as SQLite Queue
    participant Net as Single-Request Queue

    OS->>App: Launch silently (low priority, zero UI)
    App->>DB: Check paused / waiting / retryable items
    alt Queue empty or completed
        App-->>OS: Exit immediately (code 0, 0 CPU/RAM/battery)
    else Work remains
        App->>App: Single-shot wait (startup_delay_seconds)
        App->>Net: Resume sequentially (no UI redraws, 15s SQLite throttle)
        Net-->>App: Complete or hit non-recoverable blocker
        App-->>OS: Emit background_idle & exit cleanly
    end
```

## Obsidian Precision Design System (Merged from `DESIGN.md`)

Created in Google Stitch (`projects/9750480224955945563`) — flat tonal dark surfaces, 1px hairline borders, tabular monospace metrics, and a restrained crimson accent reserved strictly for primary actions and active progress.

### Color Tokens

| Token | Hex | Purpose |
| :--- | :--- | :--- |
| `primary` | `#E11D48` | Primary actions & active progress bar |
| `on-primary` | `#FFFFFF` | Text on crimson buttons |
| `surface` | `#0D0F12` | Main window background |
| `surface-container-low` | `#12151A` | Sidebar rail & panels |
| `surface-container` | `#161A20` | Cards & list rows |
| `surface-container-high` | `#1D222A` | Inputs & raised controls |
| `outline-variant` | `#262C36` | 1px hairline dividers |
| `on-surface` | `#F1F5F9` | Primary foreground text |
| `on-surface-variant` | `#94A3B8` | Secondary muted labels |
| `success` | `#10B981` | Completed badges & verified merges |
| `info` | `#38BDF8` | Analyzing & active network status |
| `warning` | `#F59E0B` | Rate-limit countdown & retries |
| `error` | `#EF4444` | Failed items & blockers |

### Typography, Spacing & Shapes

- **Typefaces:** `Red Hat Text` (headings), `Instrument Sans` (body & controls), `Red Hat Mono` (speeds, percentages, durations, tabular metrics). Windows falls back gracefully to `Segoe UI` / `Consolas`.
- **Viewport & Grid:** `1280×800` default (`1000×680` min), `220px` persistent left navigation rail, strict `4px` / `8px` spacing scale (`4`, `8`, `12`, `16`, `24`, `32`).
- **Elevation & Corners:** Flat tonal layering with 1px hairline borders (zero drop shadows, zero heavy gradients, zero blur). Corner radii: `4px` (`sm`), `6px` (`default`), `8px` (`md`), `10px` (`lg`), `9999px` (pills).
