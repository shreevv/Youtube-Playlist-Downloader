# Changelog

All notable changes are tracked in the root [CHANGELOG.md](https://github.com/shreevv/Youtube-Playlist-Downloader/blob/main/CHANGELOG.md).

## 1.1.0 (2026-12-29)

- **Battery efficiency:** Adaptive single-shot scheduler (`0` idle wakeups), hidden UI signal suppression, throttled SQLite progress writes (`10s` AC / `15s` battery), and `BELOW_NORMAL_PRIORITY_CLASS` on battery / background runs.
- **Silent Windows startup auto-resume:** `--background` boot resume with `15s` network settle delay, zero UI allocation, automatic resume of paused/interrupted/retryable failed items, and immediate exit when idle or blocked.
- **Windows Task Manager identity:** Embedded `VSVersionInfo` (`packaging/version_info.txt`), `AppUserModelID`, persistent `HKCU\...\Run` entry while enabled, `--data-dir` CLI support, and updated `run.bat`.
- **Open-source engineering suite:** CI (`ruff`, `pytest --cov`, SPDX SBOM, `mkdocs build --strict`), CodeQL, Dependabot, GitHub Pages docs, portable ZIP + `SHA256SUMS.txt` releases, YAML issue forms, `CITATION.cff`, `CODE_OF_CONDUCT.md`, `SUPPORT.md`, `MAINTAINERS.md`, and `THIRD_PARTY_NOTICES.md`.

## 1.0.0 (2026-12-27)

- Initial public release with Google Stitch Obsidian Precision UI, playlist analysis & selection, strict single-request safe mode, `yt-dlp-ejs` offline JS solver, single-pass FFmpeg merging with embedded subtitles, Repair Unmerged tool, Smart Recovery, SQLite WAL history + `archive.txt` sync, and PyInstaller + Inno Setup packaging.
