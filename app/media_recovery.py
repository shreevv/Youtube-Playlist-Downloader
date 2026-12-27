"""Robust single-pass FFmpeg merging, subtitle embedding, probing & orphan recovery.

Uses bundled or system ffmpeg directly (no ffprobe dependency) so long videos:
- merge video + audio + subtitles in a single stream-copy pass (no 3x disk rewrite),
- report live 0%->100% progress instead of appearing frozen at 99%,
- write atomically to a staging file and verify output before removing source streams,
- fall back automatically (MP4 -> MKV, and video+audio-only if a subtitle track breaks),
- recover leftover unmerged .fXXX stream sets from earlier crashes/interruptions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Callable, Optional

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


def _classify_stream_role(file_path: Path, ffmpeg_path: Optional[str]) -> str:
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


def _matches_filter(stem: str, stem_filter: Optional[str], video_id_filter: Optional[str]) -> bool:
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
    stem_filter: Optional[str] = None,
    video_id_filter: Optional[str] = None,
    ffmpeg_path: Optional[str] = None,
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


def _atomic_replace_windows(src: Path, dst: Path, retries: int = 6) -> None:
    """Replace dst with src safely, retrying transient Windows file locks (e.g. AV scan)."""
    last_exc: Optional[OSError] = None
    for attempt in range(retries):
        try:
            os.replace(str(src), str(dst))
            return
        except OSError as exc:
            last_exc = exc
            time.sleep(0.4 * (attempt + 1))
    if last_exc:
        raise last_exc


def _subtitle_codec_for_container(container: str, sub_path: Path) -> str:
    c = container.lower()
    if c == "mp4":
        return "mov_text"
    if c == "webm":
        return "webvtt"
    ext = sub_path.suffix.lower()
    if ext in {".ass", ".ssa"}:
        return "ass"
    return "srt"


def _build_ffmpeg_mux_cmd(
    *,
    ffmpeg_path: str,
    video_path: Path,
    audio_path: Optional[Path],
    subtitles: list[SubtitleTrack],
    output_path: Path,
    container: str,
    total_input_bytes: int,
    faststart_max_mb: int = 500,
    title_metadata: str = "",
) -> list[str]:
    cmd: list[str] = [
        ffmpeg_path,
        "-hide_banner",
        "-y",
        "-fflags", "+genpts",
        "-loglevel", "error",
        "-progress", "pipe:1",
        "-nostats",
        "-i", str(video_path),
    ]
    next_idx = 1
    audio_idx: Optional[int] = None
    if audio_path is not None:
        cmd.extend(["-i", str(audio_path)])
        audio_idx = next_idx
        next_idx += 1

    sub_indices: list[tuple[int, SubtitleTrack]] = []
    for sub in subtitles:
        if sub.path.is_file() and sub.path.stat().st_size > 0:
            # Skip incompatible subtitles for webm (webm only accepts webvtt).
            if container == "webm" and sub.path.suffix.lower() != ".vtt":
                continue
            cmd.extend(["-i", str(sub.path)])
            sub_indices.append((next_idx, sub))
            next_idx += 1

    cmd.extend(["-map", "0:v:0"])
    if audio_idx is not None:
        cmd.extend(["-map", f"{audio_idx}:a:0"])
    else:
        cmd.extend(["-map", "0:a?"])

    for s_out_idx, (in_idx, _) in enumerate(sub_indices):
        cmd.extend(["-map", f"{in_idx}:0"])

    cmd.extend(["-c:v", "copy", "-c:a", "copy"])

    if sub_indices:
        # Use subtitle codec compatible with the target container.
        first_codec = _subtitle_codec_for_container(container, sub_indices[0][1].path)
        if container == "mkv":
            for s_out_idx, (_, track) in enumerate(sub_indices):
                cmd.extend([f"-c:s:{s_out_idx}", _subtitle_codec_for_container("mkv", track.path)])
        else:
            cmd.extend(["-c:s", first_codec])

        for s_out_idx, (_, track) in enumerate(sub_indices):
            cmd.extend([f"-metadata:s:s:{s_out_idx}", f"language={track.lang_code}"])
            if track.title:
                cmd.extend([f"-metadata:s:s:{s_out_idx}", f"title={track.title}"])
                if container == "mp4":
                    cmd.extend([f"-metadata:s:s:{s_out_idx}", f"handler_name={track.title}"])
        cmd.extend(["-disposition:s:0", "default"])

    if title_metadata:
        cmd.extend(["-metadata", f"title={title_metadata}"])

    # Avoid +faststart second full-file rewrite on huge long videos (major cause of "stuck at 99%").
    if container == "mp4" and faststart_max_mb > 0:
        if total_input_bytes < faststart_max_mb * 1024 * 1024:
            cmd.extend(["-movflags", "+faststart"])

    if container == "mkv":
        cmd.extend(["-f", "matroska"])
    elif container == "mp4":
        cmd.extend(["-f", "mp4"])
    elif container == "webm":
        cmd.extend(["-f", "webm"])

    cmd.append(str(output_path))
    return cmd


def _run_ffmpeg_with_progress(
    cmd: list[str],
    *,
    expected_duration_s: float,
    stage_label: str,
    timeout_s: float,
    cancel_event: Optional[threading.Event] = None,
    on_progress: Optional[Callable[[float, str, float, float], None]] = None,
) -> tuple[bool, bool, str]:
    """Run FFmpeg and stream progress. Returns (ok, cancelled, error_tail)."""
    stderr_lines: list[str] = []
    started = time.monotonic()

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_WIN_CREATE_NO_WINDOW,
        )
    except OSError as exc:
        return False, False, str(exc)

    def _drain_stderr() -> None:
        if proc.stderr is None:
            return
        for line in proc.stderr:
            s = line.strip()
            if s:
                stderr_lines.append(s)
                if len(stderr_lines) > 40:
                    stderr_lines.pop(0)

    stderr_thread = threading.Thread(target=_drain_stderr, daemon=True)
    stderr_thread.start()

    last_emit = 0.0
    try:
        if proc.stdout is not None:
            for raw in proc.stdout:
                if cancel_event is not None and cancel_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    stderr_thread.join(timeout=1.5)
                    return False, True, "Cancelled by user."

                if (time.monotonic() - started) > timeout_s:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    stderr_thread.join(timeout=1.5)
                    return False, False, f"FFmpeg timed out after {int(timeout_s)}s."

                m = _OUT_TIME_MS_RE.match(raw.strip())
                if m and expected_duration_s > 0:
                    cur_s = max(0.0, int(m.group(1)) / 1_000_000.0)
                    pct = min(99.9, cur_s / expected_duration_s * 100.0)
                    now = time.monotonic()
                    if on_progress and (now - last_emit >= 0.35):
                        last_emit = now
                        on_progress(pct, stage_label, cur_s, expected_duration_s)
        rc = proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        stderr_thread.join(timeout=1.5)
        return False, False, "FFmpeg did not exit cleanly after completing stdout."

    stderr_thread.join(timeout=2.0)
    if rc == 0:
        if on_progress:
            on_progress(100.0, stage_label, expected_duration_s, expected_duration_s)
        return True, False, ""
    return False, False, "\n".join(stderr_lines[-8:]) or f"FFmpeg exited with code {rc}."


def merge_streams_with_ffmpeg(
    *,
    ffmpeg_path: str,
    video_path: Path,
    audio_path: Optional[Path],
    output_stem_path: Path,
    target_container: str = "mp4",
    subtitles: Optional[list[SubtitleTrack]] = None,
    title_metadata: str = "",
    fallback_to_mkv: bool = True,
    faststart_max_mb: int = 500,
    min_timeout_minutes: int = 30,
    keep_source_files: bool = False,
    keep_subtitle_files: bool = False,
    extra_cleanup_files: Optional[list[Path]] = None,
    cancel_event: Optional[threading.Event] = None,
    on_progress: Optional[Callable[[float, str, float, float], None]] = None,
    on_log: Optional[Callable[[str, str], None]] = None,
) -> MergeResult:
    """Atomically merge video + optional audio + subtitles in a single FFmpeg pass."""
    target_ext = (target_container or "mp4").lower().lstrip(".")
    if target_ext not in {"mp4", "mkv", "webm"}:
        target_ext = "mp4"

    if not video_path.is_file():
        return MergeResult(success=False, error_message=f"Video stream file not found: {video_path}")
    if audio_path is not None and not audio_path.is_file():
        return MergeResult(success=False, error_message=f"Audio stream file not found: {audio_path}")

    sub_tracks = [s for s in (subtitles or []) if s.path.is_file() and s.path.stat().st_size > 0]
    total_input_bytes = video_path.stat().st_size + (audio_path.stat().st_size if audio_path else 0)
    ok_space, free_b, req_b = check_disk_space(output_stem_path.parent, total_input_bytes)
    if not ok_space:
        return MergeResult(
            success=False,
            error_message=(
                f"Not enough free disk space to merge safely "
                f"({free_b / (1024**3):.2f} GB free, need ~{req_b / (1024**3):.2f} GB). "
                "Source stream files were preserved."
            ),
        )

    v_probe = probe_media(ffmpeg_path, video_path)
    expected_duration = v_probe.duration_seconds
    total_gb = total_input_bytes / (1024 ** 3)
    timeout_s = float(min(7200, max(min_timeout_minutes * 60, 600 + int(total_gb * 180))))

    # Build ordered fallback ladder so multi-GB video+audio streams are never lost.
    attempts: list[tuple[str, bool]] = [(target_ext, bool(sub_tracks))]
    if sub_tracks and fallback_to_mkv and target_ext != "mkv":
        attempts.append(("mkv", True))
    if sub_tracks:
        attempts.append((target_ext, False))
    if fallback_to_mkv and target_ext != "mkv":
        attempts.append(("mkv", False))

    last_error = ""
    for container, use_subs in attempts:
        final_path = output_stem_path.with_suffix(f".{container}")
        staging_path = output_stem_path.parent / f"{output_stem_path.name}.merging.{container}"
        if staging_path.exists():
            try:
                staging_path.unlink()
            except OSError:
                pass

        active_subs = sub_tracks if use_subs else []
        stage = (
            f"Merging + embedding {len(active_subs)} subtitle(s) ({container.upper()})"
            if active_subs
            else f"Merging video & audio ({container.upper()})"
        )
        if on_log:
            on_log("info", f"{stage}: {final_path.name}")

        cmd = _build_ffmpeg_mux_cmd(
            ffmpeg_path=ffmpeg_path,
            video_path=video_path,
            audio_path=audio_path,
            subtitles=active_subs,
            output_path=staging_path,
            container=container,
            total_input_bytes=total_input_bytes,
            faststart_max_mb=faststart_max_mb,
            title_metadata=title_metadata,
        )

        ok, cancelled, err = _run_ffmpeg_with_progress(
            cmd,
            expected_duration_s=expected_duration,
            stage_label=stage,
            timeout_s=timeout_s,
            cancel_event=cancel_event,
            on_progress=on_progress,
        )
        if cancelled:
            staging_path.unlink(missing_ok=True)
            return MergeResult(success=False, cancelled=True, error_message="Merge cancelled; source files preserved.")

        if not ok:
            staging_path.unlink(missing_ok=True)
            last_error = err
            if on_log:
                on_log("warning", f"FFmpeg attempt ({container.upper()}, subs={use_subs}) failed: {err}")
            continue

        # Verify integrity before committing or deleting any source stream file.
        if on_progress:
            on_progress(100.0, "Verifying merged file", expected_duration, expected_duration)
        out_probe = probe_media(ffmpeg_path, staging_path)
        size_ok = staging_path.is_file() and staging_path.stat().st_size > 1024
        duration_ok = True
        if expected_duration >= 5.0 and out_probe.duration_seconds > 0:
            duration_ok = out_probe.duration_seconds >= (expected_duration * 0.90)
        needs_audio = audio_path is not None or v_probe.has_audio

        if not (size_ok and out_probe.readable and out_probe.has_video and (not needs_audio or out_probe.has_audio) and duration_ok):
            staging_path.unlink(missing_ok=True)
            last_error = (
                f"Merged output failed verification "
                f"(readable={out_probe.readable}, video={out_probe.has_video}, "
                f"audio={out_probe.has_audio}, dur={out_probe.duration_seconds:.1f}s vs {expected_duration:.1f}s)."
            )
            if on_log:
                on_log("warning", last_error)
            continue

        try:
            _atomic_replace_windows(staging_path, final_path)
        except OSError as exc:
            staging_path.unlink(missing_ok=True)
            last_error = f"Could not finalize merged file '{final_path.name}': {exc}"
            if on_log:
                on_log("error", last_error)
            continue

        # Delete intermediate streams only after atomic commit & verification succeeded.
        if not keep_source_files:
            to_delete: list[Path] = []
            if video_path != final_path:
                to_delete.append(video_path)
            if audio_path is not None and audio_path != final_path:
                to_delete.append(audio_path)
            if extra_cleanup_files:
                to_delete.extend(p for p in extra_cleanup_files if p != final_path)
            for p in to_delete:
                try:
                    p.unlink(missing_ok=True)
                except OSError as exc:
                    logger.warning("Could not remove intermediate file %s: %s", p, exc)

        if use_subs and not keep_subtitle_files:
            for tr in active_subs:
                try:
                    tr.path.unlink(missing_ok=True)
                except OSError:
                    pass

        sub_warning = ""
        if sub_tracks and not use_subs:
            sub_warning = (
                "Video and audio were saved safely, but subtitles could not be embedded "
                "(sidecar subtitle file(s) kept alongside video)."
            )
        used_fallback = container != target_ext
        if used_fallback and on_log:
            on_log("warning", f"{target_ext.upper()} mux failed; saved safely as {container.upper()}.")

        return MergeResult(
            success=True,
            output_path=str(final_path),
            file_size_bytes=final_path.stat().st_size,
            duration_seconds=out_probe.duration_seconds,
            embedded_subtitle_count=len(out_probe.subtitle_codecs) if use_subs else 0,
            container=container,
            used_fallback_container=used_fallback,
            subtitles_skipped_warning=sub_warning,
        )

    return MergeResult(
        success=False,
        error_message=f"All FFmpeg merge attempts failed (source files preserved): {last_error}",
    )


def repair_unmerged_group(
    group: UnmergedGroup,
    *,
    ffmpeg_path: str,
    target_container: str = "mp4",
    fallback_to_mkv: bool = True,
    faststart_max_mb: int = 500,
    min_timeout_minutes: int = 30,
    keep_subtitle_files: bool = False,
    cancel_event: Optional[threading.Event] = None,
    on_progress: Optional[Callable[[float, str, float, float], None]] = None,
    on_log: Optional[Callable[[str, str], None]] = None,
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
