"""Single-pass FFmpeg copy muxing with live progress & automatic container fallbacks."""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from app.recovery.probe import (
    _OUT_TIME_MS_RE,
    _WIN_CREATE_NO_WINDOW,
    MergeResult,
    SubtitleTrack,
    _atomic_replace_windows,
    check_disk_space,
    probe_media,
)

logger = logging.getLogger("yt_downloader.media")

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
    audio_path: Path | None,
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
    audio_idx: int | None = None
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

    for _s_out_idx, (in_idx, _) in enumerate(sub_indices):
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
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[float, str, float, float], None] | None = None,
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
    audio_path: Path | None,
    output_stem_path: Path,
    target_container: str = "mp4",
    subtitles: list[SubtitleTrack] | None = None,
    title_metadata: str = "",
    fallback_to_mkv: bool = True,
    faststart_max_mb: int = 500,
    min_timeout_minutes: int = 30,
    keep_source_files: bool = False,
    keep_subtitle_files: bool = False,
    extra_cleanup_files: list[Path] | None = None,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[float, str, float, float], None] | None = None,
    on_log: Callable[[str, str], None] | None = None,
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
