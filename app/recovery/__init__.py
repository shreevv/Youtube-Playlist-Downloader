"""Single-pass FFmpeg merging, probing, and unmerged stream recovery package."""

from app.recovery.merger import (
    _build_ffmpeg_mux_cmd,
    _run_ffmpeg_with_progress,
    _subtitle_codec_for_container,
    merge_streams_with_ffmpeg,
)
from app.recovery.probe import (
    MediaProbe,
    MergeResult,
    SubtitleTrack,
    UnmergedGroup,
    _atomic_replace_windows,
    check_disk_space,
    normalize_iso639,
    probe_media,
    subtitle_track_from_path,
)
from app.recovery.repair import discover_unmerged_groups, repair_unmerged_group

__all__ = [
    "MediaProbe",
    "MergeResult",
    "SubtitleTrack",
    "UnmergedGroup",
    "_atomic_replace_windows",
    "_build_ffmpeg_mux_cmd",
    "_run_ffmpeg_with_progress",
    "_subtitle_codec_for_container",
    "check_disk_space",
    "discover_unmerged_groups",
    "merge_streams_with_ffmpeg",
    "normalize_iso639",
    "probe_media",
    "repair_unmerged_group",
    "subtitle_track_from_path",
]
