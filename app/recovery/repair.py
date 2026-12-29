"""Scanner & safe recovery runner for leftover unmerged .fXXX stream groups."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

from app.recovery.merger import merge_streams_with_ffmpeg
from app.recovery.probe import (
    _AUDIO_EXTS,
    _INTERMEDIATE_STREAM_RE,
    _PARTIAL_RE,
    _SUB_EXTS,
    _SUBTITLE_RE,
    _VIDEO_EXTS,
    MergeResult,
    UnmergedGroup,
    probe_media,
    subtitle_track_from_path,
)


def _classify_stream_role(file_path: Path, ffmpeg_path: str | None) -> str:
    """Return 'video', 'audio', 'both', or 'unknown' for a candidate stream file."""
    if ffmpeg_path:
        pr = probe_media(ffmpeg_path, file_path)
        if pr.readable:
            if pr.has_video and pr.has_audio:
                return "both"
            if pr.has_video:
                return "video"
            if pr.has_audio:
                return "audio"
    ext = file_path.suffix.lower()
    if ext in _AUDIO_EXTS:
        return "audio"
    if ext in _VIDEO_EXTS:
        return "video"
    return "unknown"


def _matches_filter(stem: str, stem_filter: str | None, video_id_filter: str | None) -> bool:
    if stem_filter and stem.lower() != stem_filter.lower():
        if not stem.lower().startswith(stem_filter.lower()):
            return False
    if video_id_filter and f"[{video_id_filter}]" not in stem:
        if video_id_filter not in stem:
            return False
    return True


def discover_unmerged_groups(
    directory: Path | str,
    *,
    stem_filter: str | None = None,
    video_id_filter: str | None = None,
    ffmpeg_path: str | None = None,
    recursive: bool = False,
) -> list[UnmergedGroup]:
    """Scan a folder for leftover yt-dlp intermediate .fXXX stream sets and .part files."""
    root = Path(directory)
    if not root.exists():
        return []

    iterator = root.rglob("*") if recursive else root.iterdir()
    groups: dict[tuple[Path, str], UnmergedGroup] = {}
    candidate_subs: list[Path] = []

    for entry in iterator:
        if not entry.is_file():
            continue
        name = entry.name
        if ".merging." in name or name.endswith(".temp.mp4") or name.endswith(".temp.mkv"):
            continue

        part_m = _PARTIAL_RE.match(name)
        if part_m:
            stem = part_m.group("stem")
            if _matches_filter(stem, stem_filter, video_id_filter):
                key = (entry.parent, stem)
                g = groups.setdefault(key, UnmergedGroup(stem=stem, output_dir=entry.parent))
                g.partial_files.append(entry)
                try:
                    g.total_bytes += entry.stat().st_size
                except OSError:
                    pass
            continue

        stream_m = _INTERMEDIATE_STREAM_RE.match(name)
        if stream_m:
            stem = stream_m.group("stem")
            if _matches_filter(stem, stem_filter, video_id_filter):
                key = (entry.parent, stem)
                g = groups.setdefault(key, UnmergedGroup(stem=stem, output_dir=entry.parent))
                role = _classify_stream_role(entry, ffmpeg_path)
                if role in {"video", "both"}:
                    g.video_files.append(entry)
                elif role == "audio":
                    g.audio_files.append(entry)
                try:
                    g.total_bytes += entry.stat().st_size
                except OSError:
                    pass
            continue

        if entry.suffix.lower() in _SUB_EXTS:
            candidate_subs.append(entry)

    # Attach matching subtitle sidecar files to discovered groups.
    for sub in candidate_subs:
        sub_m = _SUBTITLE_RE.match(sub.name)
        if not sub_m:
            continue
        sub_stem = sub_m.group("stem")
        key = (sub.parent, sub_stem)
        if key in groups:
            groups[key].subtitle_files.append(sub)

    def _sort_largest(paths: list[Path]) -> list[Path]:
        return sorted(paths, key=lambda p: p.stat().st_size if p.exists() else 0, reverse=True)

    result = list(groups.values())
    for g in result:
        g.video_files = _sort_largest(g.video_files)
        g.audio_files = _sort_largest(g.audio_files)
        g.subtitle_files = sorted(g.subtitle_files, key=lambda p: p.name.lower())
        g.partial_files = sorted(g.partial_files, key=lambda p: p.name.lower())
    return sorted(result, key=lambda g: (str(g.output_dir), g.stem.lower()))


def repair_unmerged_group(
    group: UnmergedGroup,
    *,
    ffmpeg_path: str,
    target_container: str = "mp4",
    fallback_to_mkv: bool = True,
    faststart_max_mb: int = 500,
    min_timeout_minutes: int = 30,
    keep_subtitle_files: bool = False,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[float, str, float, float], None] | None = None,
    on_log: Callable[[str, str], None] | None = None,
) -> MergeResult:
    """Repair a discovered UnmergedGroup on disk without re-downloading."""
    if group.partial_files:
        return MergeResult(
            success=False,
            error_message=(
                f"Cannot merge '{group.stem}' yet: {len(group.partial_files)} incomplete .part file(s) remain. "
                "Resume the download so yt-dlp finishes them first."
            ),
        )
    if not group.video_files:
        return MergeResult(success=False, error_message=f"No complete video stream found for '{group.stem}'.")

    video_path = group.video_files[0]
    audio_path = group.audio_files[0] if group.audio_files else None
    sub_tracks = [subtitle_track_from_path(p, stem=group.stem) for p in group.subtitle_files]
    output_stem_path = group.output_dir / group.stem

    extras = group.video_files[1:] + (group.audio_files[1:] if audio_path else [])
    return merge_streams_with_ffmpeg(
        ffmpeg_path=ffmpeg_path,
        video_path=video_path,
        audio_path=audio_path,
        output_stem_path=output_stem_path,
        target_container=target_container,
        subtitles=sub_tracks,
        title_metadata=group.stem,
        fallback_to_mkv=fallback_to_mkv,
        faststart_max_mb=faststart_max_mb,
        min_timeout_minutes=min_timeout_minutes,
        keep_subtitle_files=keep_subtitle_files,
        extra_cleanup_files=extras,
        cancel_event=cancel_event,
        on_progress=on_progress,
        on_log=on_log,
    )
