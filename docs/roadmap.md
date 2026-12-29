# Roadmap

## Completed

- [x] **v1.0.0 — Obsidian Precision Redesign & Core Engine**
  - Google Stitch `DESIGN.md` desktop UI (`Dashboard`, `Analyze`, `Queue`, `History`, `Playlists`, `Repair`, `Settings`).
  - Strict 1-video, 1-HTTP-request-at-a-time mode with bundled offline `yt-dlp-ejs` and `16 MB` single-stream RAM buffer.
  - Single-pass FFmpeg merging with live progress, atomic `.merging.<ext>` verification, `MP4 → MKV` fallback, embedded subtitles, and **Repair Unmerged**.
  - Smart Traffic Protection & Smart Recovery banner, SQLite WAL history + `archive.txt` sync, and browser cookie support.
- [x] **v1.1.0 — Ultra-Low Battery, Silent Boot Auto-Resume & Task Manager Identity**
  - Single-shot adaptive wakeups (`0` idle polling), hidden UI signal suppression, and AC/battery SQLite write throttling.
  - Silent `--background` startup resume that exits immediately when idle or blocked.
  - Embedded Windows `VERSIONINFO` + `AppUserModelID` + persistent **Task Manager → Startup apps** entry + `--data-dir` support.
- [x] **Repository & Release Engineering**
  - Ruff linting, `pytest-cov` coverage reporting, CodeQL analysis, Dependabot, SPDX 2.3 SBOM generator, SHA-256 release checksums, portable ZIP packaging, YAML Issue Forms, governance docs, demo GIF, and MkDocs Material site.

## Planned

- [ ] Optional audio-only playlist normalization & custom FFmpeg post-processing presets.
- [ ] Exportable playlist queue snapshots (JSON) for moving queues across Windows machines.
- [ ] Optional Windows toast notifications toggle (off by default to keep background mode silent).
- [ ] Reproducible code-signing setup once an open-source signing certificate is available.
- [ ] Community-requested UI translations / localization (`i18n`).
