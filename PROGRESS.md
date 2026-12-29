# PROGRESS.md

**Last Updated:** 2026-12-29 08:57 +05:30  
**Current Phase:** v1.1.0 — Battery Efficiency & Silent Auto-Resume on Windows Startup  
**Current Task:** Finalizing clean commits and pushing `clean-main:main` to GitHub  
**Task Start Time:** 2026-12-29 08:56 +05:30  
**Task Deadline:** 2026-12-29 09:05 +05:30

## Completed Work
- [x] **Phase 1:** Full audit, `PROJECT_AUDIT.md`, `IMPLEMENTATION_PLAN.md`, `PROGRESS.md`.
- [x] **Phase 2 (Google Stitch MCP):** Created `projects/9750480224955945563`, explored 3 directions (`Option A — Obsidian Precision`, `Option B — Studio Media`, `Option C — Command Utility`), generated 5 additional full-suite desktop screens (`Playlist Analysis`, `Active Downloads & Smart Recovery`, `Download History`, `Settings`, `States — Empty, Error & Completed`), saved official `DESIGN.md`, and previewed inline.
- [x] **Phase 3 (Backend):** Added `thumbnail_url` + `total_duration_seconds` + safe SQLite migration, `analyze_url()` / `enqueue_selected()`, sequential LRU `ThumbnailLoader` (`app/thumbnails.py`), and crisp SVG vector icon library (`app/ui/icons.py`).
- [x] **Phase 4/5 (Frontend):** Rebuilt entire PySide6 app matching `DESIGN.md` (`220px` sidebar shell, 7 full pages, thumbnails, loading skeletons, empty states, completion banner, Smart Recovery banner, flicker-free updates). Fixed pill height, `&` mnemonic tab labels, and history column widths caught during visual inspection.
- [x] **Phase 6 (QA):** Expanded pytest suite to **20 / 20 passing** (`3.94s`), including playlist analysis/selection/ordering, duplicate prevention, legacy SQLite migration, 60-video playlist, real FFmpeg single-pass muxing & embedded subtitles.
- [x] **Phase 7 (Branding & Screenshots):** Generated `assets/app_icon.{svg,png,ico}`, `assets/banner.png`, `assets/social_preview.png`, and captured all 7 genuine running app screenshots in `docs/screenshots/`.
- [x] **Phase 8 (Docs & Templates):** Rewrote `README.md` with banner, screenshots, Mermaid diagram, install/usage/troubleshooting; updated `.gitignore`; added `LICENSE`, `CONTRIBUTING.md`, `CHANGELOG.md`, `SECURITY.md`, issue/PR templates, `packaging/installer.iss`, and `.github/workflows/release.yml`.
- [x] **Phase 9 (Build & Packaging):** Built and smoke-tested `dist/YouTubeDownloader.exe` (`96.8 MB`, `EXE_ALIVE=True`, `DB_EXISTS=True`, custom `app_icon.ico`, bundled FFmpeg + `yt-dlp-ejs`). Prepared `packaging/installer.iss` and `.github/workflows/release.yml` for GitHub Actions Windows EXE + Inno Setup installer + Release on `v*` tags.
- [x] **Phase 10 (Initial Clean Publish):** Clean branch `clean-main` (`2bab093`) and tag `v1.0.0` pushed to `https://github.com/shreevv/Youtube-Playlist-Downloader.git` (legacy local `main` at `d33b7a7` kept untouched locally and never pushed).
- [x] **Battery Efficiency & Silent Windows Auto-Resume (`v1.1.0`):**
  - Added `app/power_startup.py` (`BELOW_NORMAL_PRIORITY_CLASS`, `GetSystemPowerStatus` battery detection, per-user `HKCU\...\Run` auto-registration only while unfinished downloads exist, `SingleInstanceGuard` local IPC).
  - Updated `app/queue_manager.py`: replaced 1s polling timer with adaptive single-shot sleep timer (0 idle wakeups; exact sleep across cooldowns when hidden), throttled SQLite progress writes (`10s` AC / `15s` battery, immediate at `>=99%`), suppressed hidden UI signals, disabled auto-update timer in `--background` mode, and auto-resumed paused/interrupted/retryable failed items on boot while keeping `skipped` items skipped.
  - Updated `app/main.py`: added `--background` silent launch flag, lazy `MainWindow` creation on IPC `SHOW`, immediate clean exit when no resumable work remains (removing Run key), and automatic exit on `background_idle`.
  - Updated `app/models.py`, `app/ui/main_window.py`, `app/ui/views.py` (`Power && Updates` tab), `README.md`, and `CHANGELOG.md`.
  - Added `tests/test_power_startup.py`; full test suite passed (**24 / 24** in `5.07s`).
  - Rebuilt `dist/YouTubeDownloader.exe` (`96.81 MB`) and smoke-tested: normal offscreen launch alive after 6s; `--background` launch with empty DB exited cleanly (`code=0`, `4.86s`) with `HKCU\...\Run` unregistered.
  - Secret scan clean and concurrency regression check clean (strict 1-video, 1-request-at-a-time preserved).

## Pending Work
- [ ] Commit `v1.1.0` changes on `clean-main` and push `origin clean-main:main`.

## Errors / Blockers Encountered
- `@google/stitch` CLI not installed → used connected `StitchMCP` directly.
- `gh` CLI and `ISCC.exe` (Inno Setup) not installed locally → configured `.github/workflows/release.yml` to build installers and publish releases on `v*` tags.
- `tests/test_power_startup.py::test_single_instance_guard_wakes_running_instance` initially failed under synchronous `processEvents()` after `test_gui.py` → fixed `_active_conns` retention + `waitForDisconnected(400)` in `SingleInstanceGuard` and `QEventLoop` in test (all 24/24 passing).
- Legacy local branch `main` (`d33b7a7`) retains unpushed 497.3 MB `.venv`/`dist`/`data` blobs → never pushed; all pushes go via `clean-main:main`.

## Next Action
Stage explicit changed/new files, commit on `clean-main` with apt commit messages, push `origin clean-main:main`, and verify remote `refs/heads/main`.
