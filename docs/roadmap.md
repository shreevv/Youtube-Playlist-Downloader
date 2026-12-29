# Roadmap

Active planning and future enhancements are tracked directly on GitHub under the [**`v1.2.0` Milestone**](https://github.com/shreevv/Youtube-Playlist-Downloader/milestone/1) instead of root-level markdown scratchpads.

## Completed

- [x] **v1.0.0 — Obsidian Precision Redesign & Core Engine**
  - Google Stitch Obsidian Precision UI ([Architecture & Design System](architecture.md)): `Dashboard`, `Analyze`, `Queue`, `History`, `Playlists`, `Repair`, `Settings`.
  - Strict 1-video, 1-HTTP-request-at-a-time mode with bundled offline `yt-dlp-ejs` and `16 MB` single-stream RAM buffer.
  - Single-pass FFmpeg merging with live progress, atomic `.merging.<ext>` verification, `MP4 → MKV` fallback, embedded subtitles, and **Repair Unmerged**.
  - Smart Traffic Protection & Smart Recovery banner, SQLite WAL history + `archive.txt` sync, and browser cookie support.
- [x] **v1.1.0 — Battery Efficiency, Silent Boot Resume & Task Manager Identity**
  - Single-shot adaptive wakeups (`0` idle polling), hidden UI signal suppression, and AC/battery SQLite write throttling.
  - Silent `--background` startup resume that exits immediately when idle or blocked.
  - Embedded Windows `VERSIONINFO`, `AppUserModelID`, persistent Task Manager → Startup apps entry, `--data-dir` support, and updated `run.bat`.
- [x] **Modular Architecture, CLI & Cross-Platform Release Engineering**
  - Decomposed monolithic files into `app/db/`, `app/engine/`, `app/recovery/`, `app/queue/`, `app/ui/views/`, and `app/ui/shell/`.
  - Added OS adapters (`app/platform_adapter.py`), headless **`ytpd-cli`** (`app/cli.py`), WinGet/Scoop manifests, and Windows/Linux AppImage/macOS `.dmg` matrix release workflow.
  - Expanded pytest suite to `50` tests with `tests/conftest.py` and enforced `>= 80%` core coverage (`80.7%`) in CI.
  - Cleaned root-level scratchpad docs and merged `DESIGN.md` into [architecture.md](architecture.md).

## Tracked Next (`v1.2.0` Milestone)

- [#15](https://github.com/shreevv/Youtube-Playlist-Downloader/issues/15) — Optional audio-only playlist normalization & custom FFmpeg presets.
- [#16](https://github.com/shreevv/Youtube-Playlist-Downloader/issues/16) — Export and import playlist queue snapshots (JSON).
- [#17](https://github.com/shreevv/Youtube-Playlist-Downloader/issues/17) — Opt-in Windows toast notifications toggle (default off).
- [#18](https://github.com/shreevv/Youtube-Playlist-Downloader/issues/18) — Code signing and community UI localization (`i18n`).
