"""Headless CLI entry point (``ytpd-cli``) sharing the GUI engine & SQLite DB.

Enables scripting, scheduled Watch Mode playlist syncing, folder repair, and
status inspection without launching a Qt window. Strictly preserves 1-video,
1-HTTP-request-at-a-time safety.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from pathlib import Path

from app import __version__
from app.config import (
    configure_logging,
    get_db_path,
    resolve_archive_path,
    resolve_download_dir,
    sanitize_folder_name,
    set_data_dir_override,
)
from app.db import Database
from app.engine import DownloadEngine, find_ffmpeg
from app.models import ErrorCategory, ItemStatus, QualityPreset, QueueItem
from app.recovery import discover_unmerged_groups, repair_unmerged_group


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ytpd-cli",
        description="Headless CLI for YouTube Playlist Downloader (strict 1-request-at-a-time safe mode).",
    )
    parser.add_argument("--version", action="version", version=f"ytpd-cli {__version__}")
    parser.add_argument("--data-dir", help="Override writable data directory (downloader.db, archive.txt).")

    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Show queue stats and tracked Watch Mode playlists.")
    p_status.add_argument("--json", action="store_true", help="Print machine-readable JSON.")

    p_analyze = sub.add_parser("analyze", help="Extract playlist/video metadata without downloading.")
    p_analyze.add_argument("url", help="YouTube video or playlist URL.")
    p_analyze.add_argument("--json", action="store_true", help="Print machine-readable JSON.")

    p_dl = sub.add_parser("download", help="Queue and download a URL sequentially (1 request at a time).")
    p_dl.add_argument("url", help="YouTube video or playlist URL.")
    p_dl.add_argument(
        "--quality",
        default=None,
        choices=[p.value for p in QualityPreset],
        help="Override quality preset (e.g. 1080p, 720p, best, mp3).",
    )
    p_dl.add_argument("--output-dir", help="Override download directory.")

    p_sync = sub.add_parser("sync", help="Watch Mode: check tracked playlists and queue newly added videos.")
    p_sync.add_argument("--dry-run", action="store_true", help="Report new videos without enqueueing.")
    p_sync.add_argument("--download", action="store_true", help="Also download newly queued videos sequentially.")

    p_repair = sub.add_parser("repair", help="Scan a folder for unmerged .fXXX pairs and optionally merge them.")
    p_repair.add_argument("folder", help="Folder to scan.")
    p_repair.add_argument("--apply", action="store_true", help="Run single-pass FFmpeg merge on complete pairs.")

    return parser


def _cmd_status(db: Database, as_json: bool) -> int:
    stats = db.get_queue_stats()
    playlists = db.list_playlists()
    watched = [p for p in playlists if p.auto_update]
    payload = {
        "queue": stats,
        "tracked_playlists": len(playlists),
        "watch_mode_playlists": [
            {"id": p.id, "title": p.title, "url": p.url, "video_count": p.video_count, "completed": p.completed_count}
            for p in watched
        ],
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Queue: {stats}")
        print(f"Tracked playlists: {len(playlists)} (Watch Mode enabled: {len(watched)})")
        for p in watched:
            print(f"  - [{p.id}] {p.title} ({p.completed_count}/{p.video_count})")
    return 0


def _cmd_analyze(db: Database, engine: DownloadEngine, url: str, as_json: bool) -> int:
    settings = db.load_settings()
    extracted = engine.extract_url(url, settings=settings)
    if as_json:
        data = {
            "url": extracted.url,
            "title": extracted.title,
            "uploader": extracted.uploader,
            "is_playlist": extracted.is_playlist,
            "video_count": len(extracted.entries),
            "total_duration_seconds": extracted.total_duration_seconds,
            "entries": [
                {"index": e.playlist_index, "id": e.video_id, "title": e.title, "duration": e.duration_seconds}
                for e in extracted.entries
            ],
        }
        print(json.dumps(data, indent=2))
    else:
        print(f"{extracted.title} ({len(extracted.entries)} item(s))")
        for e in extracted.entries:
            print(f"  {e.playlist_index:03d}. {e.title} [{e.video_id}]")
    return 0


def _cmd_download(
    db: Database,
    engine: DownloadEngine,
    url: str,
    quality: str | None,
    output_dir: str | None,
) -> int:
    settings = db.load_settings()
    if quality:
        settings.quality = quality
    base_dir = Path(output_dir).expanduser().resolve() if output_dir else resolve_download_dir(settings)
    archive_path = resolve_archive_path(settings)
    archived = db.sync_archive_file(archive_path)
    extracted = engine.extract_url(url, settings=settings)

    pl_id = None
    out_dir = base_dir
    if extracted.is_playlist:
        out_dir = base_dir / sanitize_folder_name(extracted.title) if settings.use_playlist_subfolder else base_dir
        pl = db.upsert_playlist(
            url=extracted.url,
            title=extracted.title,
            uploader=extracted.uploader,
            quality=settings.quality,
            output_dir=str(out_dir),
            thumbnail_url=extracted.thumbnail_url,
            video_count=len(extracted.entries),
        )
        pl_id = pl.id

    items = [
        QueueItem(
            id=None,
            playlist_id=pl_id,
            playlist_title=extracted.title if extracted.is_playlist else "",
            video_id=e.video_id,
            url=e.url,
            title=e.title,
            uploader=e.uploader,
            playlist_index=e.playlist_index,
            duration_seconds=e.duration_seconds,
            thumbnail_url=e.thumbnail_url,
            quality=settings.quality,
            output_dir=str(out_dir),
            max_retries=settings.max_retries,
        )
        for e in extracted.entries
    ]
    added, skipped = db.add_queue_items(items, skip_archived_ids=archived)
    print(f"Queued {added} video(s) ({skipped} already completed/skipped).")

    cancel = threading.Event()
    failures = 0
    while True:
        nxt = db.get_next_pending_item()
        if nxt is None:
            break
        print(f"Downloading #{nxt.playlist_index:03d}: {nxt.title}")
        res = engine.download_item(nxt, settings, archive_path, cancel_event=cancel)
        if res.success:
            db.mark_item_completed(nxt, file_path=res.file_path, file_size_bytes=res.file_size_bytes)
            if nxt.video_id:
                db.append_archive_id(archive_path, nxt.video_id)
            print(f"  Completed: {res.file_path}")
        else:
            failures += 1
            db.mark_item_terminal_error(
                nxt,
                status=ItemStatus.FAILED,
                error_category=ErrorCategory.UNKNOWN,
                error_message=res.error_message,
            )
            print(f"  Failed: {res.error_message}")
    return 1 if failures else 0


def _cmd_sync(db: Database, engine: DownloadEngine, dry_run: bool, do_download: bool) -> int:
    settings = db.load_settings()
    archive_path = resolve_archive_path(settings)
    archived = db.sync_archive_file(archive_path)
    watched = db.list_playlists(auto_update_only=True)
    if not watched:
        print("No playlists have Watch Mode (auto-update) enabled.")
        return 0

    total_new = 0
    for pl in watched:
        extracted = engine.extract_url(pl.url, settings=settings)
        existing_done = db.get_completed_video_ids() | archived
        new_entries = [e for e in extracted.entries if e.video_id not in existing_done]
        total_new += len(new_entries)
        print(f"Watch Mode '{pl.title}': {len(new_entries)} new video(s).")
        if dry_run or not new_entries:
            continue
        out_dir = pl.output_dir or str(resolve_download_dir(settings) / sanitize_folder_name(pl.title))
        items = [
            QueueItem(
                id=None,
                playlist_id=pl.id,
                playlist_title=pl.title,
                video_id=e.video_id,
                url=e.url,
                title=e.title,
                uploader=e.uploader,
                playlist_index=e.playlist_index,
                duration_seconds=e.duration_seconds,
                thumbnail_url=e.thumbnail_url,
                quality=pl.quality or settings.quality,
                output_dir=out_dir,
                max_retries=settings.max_retries,
            )
            for e in new_entries
        ]
        added, _ = db.add_queue_items(items, skip_archived_ids=archived)
        print(f"  Enqueued {added} new item(s).")

    if do_download and not dry_run and total_new > 0:
        cancel = threading.Event()
        while (nxt := db.get_next_pending_item()) is not None:
            res = engine.download_item(nxt, settings, archive_path, cancel_event=cancel)
            if res.success:
                db.mark_item_completed(nxt, file_path=res.file_path, file_size_bytes=res.file_size_bytes)
                if nxt.video_id:
                    db.append_archive_id(archive_path, nxt.video_id)
                print(f"  Completed: {nxt.title}")
            else:
                print(f"  Failed: {nxt.title} ({res.error_message})")
                return 1
    return 0


def _cmd_repair(db: Database, folder: Path, apply_merge: bool) -> int:
    settings = db.load_settings()
    ff = find_ffmpeg(settings.ffmpeg_path)
    groups = discover_unmerged_groups(folder, ffmpeg_path=ff.path if ff else None)
    print(f"Found {len(groups)} unmerged group(s) in {folder}")
    for g in groups:
        status = "complete" if g.is_complete_pair else "incomplete"
        print(f"  - {g.stem} [{status}] (video={g.video_path is not None}, audio={g.audio_path is not None})")
        if apply_merge and g.is_complete_pair and ff:
            res = repair_unmerged_group(
                g,
                ffmpeg_path=ff.path,
                target_container=settings.merge_output_format,
                fallback_to_mkv=settings.fallback_to_mkv_on_merge_error,
            )
            print(f"    -> {'OK: ' + res.output_path if res.success else 'FAILED: ' + res.error_message}")
    return 0


def main(
    argv: list[str] | None = None,
    *,
    db_factory=Database,
    engine_factory=DownloadEngine,
) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.data_dir:
        set_data_dir_override(args.data_dir)
    configure_logging()

    db = db_factory(get_db_path())
    engine = engine_factory()
    try:
        if args.command == "status":
            return _cmd_status(db, args.json)
        if args.command == "analyze":
            return _cmd_analyze(db, engine, args.url, args.json)
        if args.command == "download":
            return _cmd_download(db, engine, args.url, args.quality, args.output_dir)
        if args.command == "sync":
            return _cmd_sync(db, engine, args.dry_run, args.download)
        if args.command == "repair":
            return _cmd_repair(db, Path(args.folder).expanduser().resolve(), args.apply)
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
