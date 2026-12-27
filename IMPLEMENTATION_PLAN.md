# Implementation Plan — Complete Redesign & Publication

**Start:** 2026-12-27 20:12 +05:30  
**Target Stack:** Preserve Python 3.12 + PySide6 + yt-dlp + yt-dlp-ejs + imageio-ffmpeg + SQLite + PyInstaller (no framework rewrite needed; PySide6 enables native dark desktop chrome, crisp typography, smooth QPropertyAnimation/opacity transitions, SVG/QPainter vector icons, and single-EXE Windows packaging).

---

## Phase Deadlines & Milestones

| Phase | Goal | Time Budget | Status |
| :--- | :--- | :--- | :--- |
| 1 | Inspect project, Git, tooling; write audit/plan/progress docs | 5 min | Done |
| 2 | Google Stitch MCP workflow: 3 design directions, pick strongest, generate full desktop screens + `DESIGN.md` | 15 min | In Progress |
| 3 | Backend enhancements: playlist metadata (thumbnail URL, total duration), selective video queueing, async thumbnail loader with LRU cache & strict single-connection safety | 10 min | Pending |
| 4 | Frontend PySide6 redesign matching `DESIGN.md`: persistent sidebar shell + Dashboard/URL input, Playlist Analysis & Video Selection, Queue & Active Downloads, History, Playlists, Repair/Traffic, Settings, Empty/Loading/Error/Completion states | 20 min | Pending |
| 5 | UX & performance polish: zero re-render flicker, debounced search, responsive resize, event-driven updates | 5 min | Pending |
| 6 | Comprehensive QA: expand pytest suite covering selection, ordering, thumbnails, restart recovery, settings persistence, UI navigation; capture real running app screenshots | 10 min | Pending |
| 7 | Branding assets: custom SVG/PNG/ICO app icon, GitHub social preview, README banner, `docs/screenshots/` | 8 min | Pending |
| 8 | Documentation & repo hygiene: fix `.gitignore`, untrack cached venv/data/binaries safely, write `README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SECURITY.md`, `LICENSE` (MIT), issue/PR templates | 8 min | Pending |
| 9 | Windows installer (`packaging/installer.iss`) + PyInstaller icon + `.github/workflows/release.yml` (test → EXE → installer → release on `v*` tags) | 10 min | Pending |
| 10 | Final verification: secret scan, diff review, pytest, EXE build & smoke test, git commit/push/tag (no force push) | 10 min | Pending |

## Strict Non-Regression Rules
- Keep **strict 1-request-at-a-time, 1-video-at-a-time** downloading (no concurrent downloading).
- Keep **`yt-dlp-ejs` + Node.js** offline JS solver bundled.
- Keep **single-pass FFmpeg merging + embedded subtitles + MP4→MKV/subtitle fallback + Repair unmerged**.
- Keep **existing user data in `data/`** untouched locally while untracking it from Git.
