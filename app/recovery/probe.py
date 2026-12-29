"""Robust single-pass FFmpeg merging, subtitle embedding, probing & orphan recovery.

Uses bundled or system ffmpeg directly (no ffprobe dependency) so long videos:
- merge video + audio + subtitles in a single stream-copy pass (no 3x disk rewrite),
- report live 0%->100% progress instead of appearing frozen at 99%,
- write atomically to a staging file and verify output before removing source streams,
- fall back automatically (MP4 -> MKV, and video+audio-only if a subtitle track breaks),
- recover leftover unmerged .fXXX stream sets from earlier crashes/interruptions.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger("yt_downloader.media")

_VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".m4v", ".mov", ".ts"}
_AUDIO_EXTS = {".m4a", ".opus", ".ogg", ".aac", ".mp3", ".flac", ".wav", ".weba"}
_SUB_EXTS = {".srt", ".vtt", ".ass", ".ssa", ".ttml", ".lrc"}

_INTERMEDIATE_STREAM_RE = re.compile(
    r"^(?P<stem>.+)\.f(?P<fmt>[A-Za-z0-9_-]+)\.(?P<ext>mp4|m4a|webm|mkv|opus|ogg|m4v|aac|mp3|flac|weba)$",
    re.IGNORECASE,
)
_PARTIAL_RE = re.compile(
    r"^(?P<stem>.+?)(?:\.f[A-Za-z0-9_-]+)?\.(?:mp4|m4a|webm|mkv|opus|ogg|m4v|aac|mp3|flac|weba|srt|vtt)"
    r"(?:\.part(?:-Frag\d+)?|\.ytdl)$",
    re.IGNORECASE,
)
_SUBTITLE_RE = re.compile(
    r"^(?P<stem>.+?)(?:\.(?P<lang>[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})?))?\.(?P<ext>srt|vtt|ass|ssa|ttml|lrc)$",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_STREAM_VIDEO_RE = re.compile(r"Stream\s+#\d+:\d+.*?:\s*Video:\s*([A-Za-z0-9_-]+)")
_STREAM_AUDIO_RE = re.compile(r"Stream\s+#\d+:\d+.*?:\s*Audio:\s*([A-Za-z0-9_-]+)")
_STREAM_SUB_RE = re.compile(r"Stream\s+#\d+:\d+.*?:\s*Subtitle:\s*([A-Za-z0-9_-]+)")
_OUT_TIME_MS_RE = re.compile(r"out_time_(?:us|ms)=(-?\d+)")

# Common ISO-639-1 -> ISO-639-2/B mapping for MP4/MKV track language tags.
_ISO_639_MAP: dict[str, str] = {
    "en": "eng",
    "es": "spa",
    "fr": "fra",
    "de": "deu",
    "it": "ita",
    "pt": "por",
    "ru": "rus",
    "ja": "jpn",
    "ko": "kor",
    "zh": "zho",
    "hi": "hin",
    "ar": "ara",
    "bn": "ben",
    "tr": "tur",
    "nl": "nld",
    "pl": "pol",
    "sv": "swe",
    "no": "nor",
    "da": "dan",
    "fi": "fin",
    "cs": "ces",
    "el": "ell",
    "he": "heb",
    "id": "ind",
    "ms": "msa",
    "th": "tha",
    "vi": "vie",
    "uk": "ukr",
    "ro": "ron",
    "hu": "hun",
    "ta": "tam",
    "te": "tel",
    "mr": "mar",
    "ur": "urd",
    "fa": "fas",
}

_WIN_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class MediaProbe:
    readable: bool = False
    duration_seconds: float = 0.0
    has_video: bool = False
    has_audio: bool = False
    has_subtitle: bool = False
    video_codec: str = ""
    audio_codec: str = ""
    subtitle_codecs: list[str] = field(default_factory=list)
    error: str = ""


@dataclass
class SubtitleTrack:
    path: Path
    lang_code: str = "und"
    title: str = ""


@dataclass
class UnmergedGroup:
    """Leftover intermediate files belonging to one video in a download folder."""

    stem: str
    output_dir: Path
    video_files: list[Path] = field(default_factory=list)
    audio_files: list[Path] = field(default_factory=list)
    subtitle_files: list[Path] = field(default_factory=list)
    partial_files: list[Path] = field(default_factory=list)
    total_bytes: int = 0

    @property
    def is_complete_pair(self) -> bool:
        return bool(self.video_files and self.audio_files and not self.partial_files)

    @property
    def has_only_video_plus_subs(self) -> bool:
        return bool(self.video_files and not self.audio_files and self.subtitle_files and not self.partial_files)


@dataclass
class MergeResult:
    success: bool
    output_path: str = ""
    file_size_bytes: int = 0
    duration_seconds: float = 0.0
    embedded_subtitle_count: int = 0
    container: str = ""
    used_fallback_container: bool = False
    subtitles_skipped_warning: str = ""
    error_message: str = ""
    cancelled: bool = False


def check_disk_space(target_dir: Path | str, needed_bytes: int, safety_buffer_bytes: int = 150 * 1024 * 1024) -> tuple[bool, int, int]:
    """Return (has_enough_space, free_bytes, required_bytes)."""
    folder = Path(target_dir)
    check_path = folder if folder.exists() else folder.parent
    while not check_path.exists() and check_path.parent != check_path:
        check_path = check_path.parent
    usage = shutil.disk_usage(str(check_path))
    required = max(0, int(needed_bytes)) + max(0, int(safety_buffer_bytes))
    return usage.free >= required, usage.free, required


def normalize_iso639(lang_tag: str) -> tuple[str, str]:
    """Map a yt-dlp language tag like 'en-US' or 'hi' to ('eng', 'en-US')."""
    clean = (lang_tag or "").strip()
    if not clean:
        return "und", "Subtitles"
    base = re.split(r"[-_]", clean, maxsplit=1)[0].lower()
    if len(base) == 3:
        return base, clean
    return _ISO_639_MAP.get(base, "und"), clean


def subtitle_track_from_path(sub_path: Path, stem: str = "") -> SubtitleTrack:
    """Infer language tag and track title from a yt-dlp subtitle filename."""
    name = sub_path.name
    lang_raw = ""
    if stem and name.startswith(stem + "."):
        remainder = name[len(stem) + 1 :]
        parts = remainder.split(".")
        if len(parts) >= 2:
            lang_raw = parts[0]
    if not lang_raw:
        m = _SUBTITLE_RE.match(name)
        if m and m.group("lang"):
            lang_raw = m.group("lang")
    code, label = normalize_iso639(lang_raw)
    return SubtitleTrack(path=sub_path, lang_code=code, title=label)


def probe_media(ffmpeg_path: str, file_path: Path | str, timeout_s: float = 20.0) -> MediaProbe:
    """Inspect streams and duration using `ffmpeg -i` (zero ffprobe dependency)."""
    p = Path(file_path)
    if not p.is_file() or p.stat().st_size == 0:
        return MediaProbe(readable=False, error="File is missing or empty.")

    try:
        proc = subprocess.run(
            [ffmpeg_path, "-hide_banner", "-i", str(p)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            creationflags=_WIN_CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return MediaProbe(readable=False, error="Timed out while inspecting media file.")
    except OSError as exc:
        return MediaProbe(readable=False, error=str(exc))

    output = proc.stderr or ""
    if "Invalid data found when processing input" in output or "moov atom not found" in output:
        return MediaProbe(readable=False, error="Media container appears incomplete or corrupted.")

    probe = MediaProbe()
    dur_m = _DURATION_RE.search(output)
    if dur_m:
        h, m, s = int(dur_m.group(1)), int(dur_m.group(2)), float(dur_m.group(3))
        probe.duration_seconds = h * 3600 + m * 60 + s

    v_m = _STREAM_VIDEO_RE.search(output)
    if v_m:
        probe.has_video = True
        probe.video_codec = v_m.group(1).lower()

    a_m = _STREAM_AUDIO_RE.search(output)
    if a_m:
        probe.has_audio = True
        probe.audio_codec = a_m.group(1).lower()

    probe.subtitle_codecs = [s.lower() for s in _STREAM_SUB_RE.findall(output)]
    probe.has_subtitle = bool(probe.subtitle_codecs)
    probe.readable = probe.has_video or probe.has_audio
    if not probe.readable:
        probe.error = "No readable video or audio stream found."
    return probe


def _atomic_replace_windows(src: Path, dst: Path, retries: int = 6) -> None:
    """Replace dst with src safely, retrying transient Windows file locks (e.g. AV scan)."""
    last_exc: OSError | None = None
    for attempt in range(retries):
        try:
            os.replace(str(src), str(dst))
            return
        except OSError as exc:
            last_exc = exc
            time.sleep(0.4 * (attempt + 1))
    if last_exc:
        raise last_exc
