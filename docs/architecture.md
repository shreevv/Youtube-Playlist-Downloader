# Architecture

YouTube Playlist Downloader is structured as a modular, offline-first PySide6 desktop application with zero cloud services or background daemons.

## High-Level Component Flow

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

## Single-Pass Merge & Verification Pipeline

To prevent downloads from stalling at 99% or losing multi-GB streams:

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

## Silent Windows Startup & Battery-Efficient Lifecycle

```mermaid
sequenceDiagram
    participant Win as Windows Login (HKCU Run)
    participant App as YouTubeDownloader.exe --background
    participant DB as SQLite Queue
    participant Net as Single-Request Queue

    Win->>App: Launch silently (BELOW_NORMAL priority, zero UI)
    App->>DB: Check resumable / paused / retryable failed items
    alt No unfinished work
        App-->>Win: Exit immediately (code 0, 0 CPU/RAM/battery)
    else Work remains
        App->>App: Single-shot wait (startup_delay_seconds)
        App->>Net: Resume sequentially (no UI redraws, 15s SQLite throttle)
        Net-->>App: Complete or hit non-recoverable blocker
        App-->>Win: Emit background_idle & exit cleanly
    end
```
