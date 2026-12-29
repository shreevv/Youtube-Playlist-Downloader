"""Strict single-request DownloadEngine backed by yt-dlp & single-pass FFmpeg."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from app.engine.options import (
    _archive_contains_video,
    _is_subtitle_error,
    build_download_options,
    build_extract_options,
    find_ffmpeg,
    is_supported_url,
)
from app.engine.postprocess import (
    _best_thumbnail_url,
    _collect_existing_subtitle_tracks,
    _default_ydl_factory,
    _deferred_ydl_factory,
    _extract_subtitle_tracks,
    _make_entry_url,
    _split_video_and_audio,
)
from app.engine.types import (
    DiskSpaceError,
    DownloadCancelled,
    DownloadProgress,
    DownloadResult,
    DownloadThrottled,
    FFmpegInfo,
    YtDlpLogCapture,
)
from app.models import AppSettings, ExtractedPlaylist, ItemStatus, QualityPreset, QueueItem
from app.recovery import (
    check_disk_space,
    discover_unmerged_groups,
    merge_streams_with_ffmpeg,
    probe_media,
    repair_unmerged_group,
)
from app.traffic import ThrottleDetector, format_duration

logger = logging.getLogger("yt_downloader.engine")

class DownloadEngine:
    """High-level extraction and single-item robust download facade around yt-dlp + FFmpeg."""

    def __init__(self, ydl_factory: Callable[[dict[str, Any]], Any] | None = None) -> None:
        self._custom_ydl_factory = ydl_factory

    def extract_url(
        self,
        url: str,
        settings: AppSettings,
        quality: str | None = None,
        single_video_only: bool = False,
    ) -> ExtractedPlaylist:
        """Extract playlist entries (preserving exact order) or a single video."""
        cleaned_url = (url or "").strip()
        if not is_supported_url(cleaned_url):
            raise ValueError("Please enter a valid YouTube video or playlist URL.")

        chosen_quality = quality or settings.quality
        log_cap = YtDlpLogCapture()
        opts = build_extract_options(
            settings, logger_obj=log_cap, single_video_only=single_video_only
        )
        factory = self._custom_ydl_factory or _default_ydl_factory

        try:
            with factory(opts) as ydl:
                info = ydl.extract_info(cleaned_url, download=False)
        except Exception as exc:
            diag = log_cap.combined_diagnostics
            detail = f"{exc}\n{diag}".strip() if diag else str(exc)
            raise RuntimeError(detail) from exc

        if not info:
            diag = log_cap.combined_diagnostics or "Could not extract metadata from this URL."
            raise RuntimeError(diag)

        is_playlist = info.get("_type") in {"playlist", "multi_video"} or "entries" in info
        if is_playlist and not single_video_only:
            raw_entries = list(info.get("entries") or [])
            title = str(info.get("title") or "YouTube Playlist").strip()
            uploader = str(info.get("uploader") or info.get("channel") or "").strip()
            items: list[QueueItem] = []

            for idx, entry in enumerate(raw_entries, start=1):
                if not entry:
                    continue
                entry_url = _make_entry_url(entry)
                video_id = str(entry.get("id") or "").strip()
                if not video_id:
                    qs = parse_qs(urlparse(entry_url).query)
                    video_id = (qs.get("v") or [f"item_{idx}"])[0]
                entry_title = str(entry.get("title") or video_id).strip()
                duration = entry.get("duration")
                duration_int = int(duration) if isinstance(duration, (int, float)) and duration > 0 else None
                entry_uploader = str(entry.get("uploader") or entry.get("channel") or uploader).strip()

                lower_title = entry_title.lower()
                initial_status = ItemStatus.WAITING.value
                initial_error = ""
                if lower_title in {"[private video]", "[deleted video]"}:
                    initial_status = ItemStatus.SKIPPED.value
                    initial_error = "Video is private or deleted."

                items.append(
                    QueueItem(
                        id=None,
                        video_id=video_id,
                        url=entry_url,
                        title=entry_title,
                        playlist_title=title,
                        uploader=entry_uploader,
                        playlist_index=idx,
                        duration_seconds=duration_int,
                        thumbnail_url=_best_thumbnail_url(entry, video_id=video_id),
                        quality=chosen_quality,
                        status=initial_status,
                        max_retries=settings.max_retries,
                        error_message=initial_error,
                    )
                )

            pl_thumb = _best_thumbnail_url(info)
            if not pl_thumb and items:
                pl_thumb = next((it.thumbnail_url for it in items if it.thumbnail_url), "")
            total_dur = sum(it.duration_seconds for it in items if it.duration_seconds) or None

            return ExtractedPlaylist(
                url=str(info.get("webpage_url") or cleaned_url),
                is_playlist=True,
                title=title,
                uploader=uploader,
                entries=items,
                thumbnail_url=pl_thumb,
                total_duration_seconds=total_dur,
            )

        video_id = str(info.get("id") or "").strip()
        if not video_id:
            raise RuntimeError("Could not determine video ID from URL.")
        title = str(info.get("title") or video_id).strip()
        uploader = str(info.get("uploader") or info.get("channel") or "").strip()
        duration = info.get("duration")
        duration_int = int(duration) if isinstance(duration, (int, float)) and duration > 0 else None
        entry_url = str(info.get("webpage_url") or cleaned_url)
        vid_thumb = _best_thumbnail_url(info, video_id=video_id)
        item = QueueItem(
            id=None,
            video_id=video_id,
            url=entry_url,
            title=title,
            uploader=uploader,
            playlist_index=1,
            duration_seconds=duration_int,
            thumbnail_url=vid_thumb,
            quality=chosen_quality,
            status=ItemStatus.WAITING.value,
            max_retries=settings.max_retries,
        )
        return ExtractedPlaylist(
            url=entry_url,
            is_playlist=False,
            title=title,
            uploader=uploader,
            entries=[item],
            thumbnail_url=vid_thumb,
            total_duration_seconds=duration_int,
        )

    def _try_recover_existing_streams(
        self,
        item: QueueItem,
        out_dir: Path,
        settings: AppSettings,
        ffmpeg_info: FFmpegInfo,
        cancel_event: threading.Event,
        on_progress: Callable[[DownloadProgress], None] | None,
        on_log: Callable[[str, str], None] | None,
    ) -> DownloadResult | None:
        groups = discover_unmerged_groups(
            out_dir,
            video_id_filter=item.video_id if item.video_id else None,
            ffmpeg_path=ffmpeg_info.path,
        )
        for group in groups:
            if not group.is_complete_pair:
                continue
            if on_log:
                on_log(
                    "info",
                    f"Recovered complete unmerged stream files on disk for '{group.stem}' — merging directly without re-downloading!",
                )

            def _merge_prog(pct: float, stage: str, cur_s: float, tot_s: float) -> None:
                if on_progress:
                    detail = (
                        f"{stage} · {int(round(pct))}% ({format_duration(cur_s)} / {format_duration(tot_s)})"
                        if tot_s > 0
                        else stage
                    )
                    on_progress(DownloadProgress(percent=pct, status="processing", stage=detail))

            mres = repair_unmerged_group(
                group,
                ffmpeg_path=ffmpeg_info.path,
                target_container=settings.merge_output_format or "mp4",
                fallback_to_mkv=settings.fallback_to_mkv_on_merge_error,
                faststart_max_mb=settings.faststart_max_mb,
                min_timeout_minutes=settings.merge_timeout_minutes,
                keep_subtitle_files=settings.keep_subtitle_files,
                cancel_event=cancel_event,
                on_progress=_merge_prog,
                on_log=on_log,
            )
            if mres.cancelled:
                return DownloadResult(success=False, cancelled=True, error_message=mres.error_message)
            if mres.success:
                notes: list[str] = ["Recovered unmerged local streams"]
                if mres.used_fallback_container:
                    notes.append(f"Saved as {mres.container.upper()} (MP4 mux incompatible)")
                if mres.subtitles_skipped_warning:
                    notes.append(mres.subtitles_skipped_warning)
                return DownloadResult(
                    success=True,
                    file_path=mres.output_path,
                    file_size_bytes=mres.file_size_bytes,
                    embedded_subtitle_count=mres.embedded_subtitle_count,
                    used_recovery=True,
                    warning_message=" · ".join(notes),
                )
        return None

    def download_item(
        self,
        item: QueueItem,
        settings: AppSettings,
        archive_path: Path,
        *,
        cancel_event: threading.Event,
        adaptive_mode: bool = False,
        on_progress: Callable[[DownloadProgress], None] | None = None,
        on_log: Callable[[str, str], None] | None = None,
    ) -> DownloadResult:
        """Download exactly one queue item robustly with single-pass FFmpeg merge & subtitle embedding."""
        ffmpeg_info = find_ffmpeg(settings.ffmpeg_path)
        is_mp3 = item.quality == QualityPreset.MP3.value
        if is_mp3 and ffmpeg_info is None:
            return DownloadResult(
                success=False,
                error_message="FFmpeg is not installed or configured (required for MP3 extraction).",
            )

        out_dir = Path(item.output_dir or settings.download_dir).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)

        # Pre-check archive before downloading anything.
        if _archive_contains_video(archive_path, item.video_id):
            return DownloadResult(success=True, skipped_archive=True)

        use_deferred_merge = (
            self._custom_ydl_factory is None
            and not is_mp3
            and ffmpeg_info is not None
        )

        # Pre-flight recovery: if complete .fXXX video+audio streams already sit on disk, merge directly!
        if (
            self._custom_ydl_factory is None
            and settings.auto_repair_unmerged
            and not is_mp3
            and ffmpeg_info is not None
        ):
            recovered = self._try_recover_existing_streams(
                item, out_dir, settings, ffmpeg_info, cancel_event, on_progress, on_log
            )
            if recovered is not None:
                return recovered

        def _run_attempt(enable_subs: bool) -> tuple[DownloadResult | None, dict[str, Any] | None, YtDlpLogCapture, str]:
            log_cap = YtDlpLogCapture(on_message=on_log)
            detector = ThrottleDetector(
                speed_threshold_bps=settings.throttle_speed_threshold_bps,
                sustained_seconds=settings.throttle_duration_seconds,
            )
            detector.reset()
            last_filepath = {"value": ""}
            disk_checked = {"done": False}
            stream_idx = {"count": 0}

            def progress_hook(data: dict[str, Any]) -> None:
                if cancel_event.is_set():
                    raise DownloadCancelled("Download paused or cancelled.")

                status = str(data.get("status") or "")
                filename = str(data.get("filename") or data.get("tmpfilename") or "")
                if filename:
                    last_filepath["value"] = filename

                if status == "downloading":
                    downloaded = int(data.get("downloaded_bytes") or 0)
                    total = int(data.get("total_bytes") or data.get("total_bytes_estimate") or 0)
                    percent = (downloaded / total * 100.0) if total > 0 else 0.0
                    speed = float(data.get("speed") or 0.0)
                    eta = data.get("eta")
                    eta_int = int(eta) if isinstance(eta, (int, float)) and eta >= 0 else None

                    # Check free disk space once when yt-dlp reports stream size.
                    if not disk_checked["done"] and total > 50 * 1024 * 1024:
                        disk_checked["done"] = True
                        ok_space, free_b, req_b = check_disk_space(out_dir, int(total * 1.15))
                        if not ok_space:
                            raise DiskSpaceError(
                                f"Not enough free disk space ({free_b / (1024**3):.2f} GB free, "
                                f"need ~{req_b / (1024**3):.2f} GB)."
                            )

                    # Never abort via ThrottleDetector near completion (prevents 99% stuck/aborted failures!).
                    remaining_bytes = max(0, total - downloaded) if total > 0 else 999_999_999
                    near_end = percent >= 90.0 or (total > 0 and remaining_bytes < 20 * 1024 * 1024)
                    if (
                        settings.adaptive_throttling
                        and not adaptive_mode
                        and not near_end
                        and detector.observe(speed)
                    ):
                        raise DownloadThrottled(
                            f"Download throttling detected ({speed / 1024:.0f} KB/s sustained)."
                        )

                    stage_label = (
                        "Downloading audio stream"
                        if stream_idx["count"] >= 1 and filename.lower().endswith((".m4a", ".webm", ".opus", ".ogg", ".part"))
                        else "Downloading video stream"
                    )
                    if on_progress:
                        on_progress(
                            DownloadProgress(
                                percent=percent,
                                speed_bps=speed,
                                eta_seconds=eta_int,
                                downloaded_bytes=downloaded,
                                total_bytes=total,
                                status="downloading",
                                filename=filename,
                                stage=stage_label,
                            )
                        )
                elif status == "finished":
                    stream_idx["count"] += 1
                    detector.reset()
                    if on_progress:
                        on_progress(
                            DownloadProgress(
                                percent=99.0,
                                speed_bps=0.0,
                                eta_seconds=0,
                                status="processing",
                                filename=filename,
                                stage="Preparing to merge streams",
                            )
                        )

            def postprocessor_hook(data: dict[str, Any]) -> None:
                if cancel_event.is_set():
                    raise DownloadCancelled("Download paused or cancelled.")
                pp_name = str(data.get("postprocessor") or "")
                pp_status = str(data.get("status") or "")
                info_dict = data.get("info_dict") or {}
                fp = str(info_dict.get("filepath") or info_dict.get("_filename") or "")
                if fp:
                    last_filepath["value"] = fp
                if on_progress and pp_status in {"started", "processing"}:
                    friendly = {
                        "Merger": "Merging video & audio…",
                        "FFmpegMerger": "Merging video & audio…",
                        "SubtitlesConvertor": "Converting subtitles…",
                        "EmbedSubtitle": "Embedding subtitles into video…",
                        "ExtractAudio": "Converting to MP3 audio…",
                        "Metadata": "Writing metadata tags…",
                    }.get(pp_name, f"Processing ({pp_name})…")
                    on_progress(DownloadProgress(percent=99.0, status="processing", filename=fp, stage=friendly))

            opts = build_download_options(
                item=item,
                settings=settings,
                archive_path=archive_path,
                ffmpeg_info=ffmpeg_info,
                adaptive_mode=adaptive_mode,
                defer_merge=use_deferred_merge,
                enable_subtitles=enable_subs,
                progress_hook=progress_hook,
                postprocessor_hook=postprocessor_hook,
                logger_obj=log_cap,
            )

            factory = self._custom_ydl_factory or (
                _deferred_ydl_factory if use_deferred_merge else _default_ydl_factory
            )

            handoff: dict[str, Any] | None = None
            try:
                with factory(opts) as ydl:
                    info = ydl.extract_info(item.url, download=True)
                    handoff = getattr(ydl, "captured_handoff", None)
                    if isinstance(info, dict):
                        requested = info.get("requested_downloads") or []
                        if requested and isinstance(requested[0], dict):
                            fp = str(requested[0].get("filepath") or "")
                            if fp:
                                last_filepath["value"] = fp
                        if not last_filepath["value"]:
                            last_filepath["value"] = str(info.get("_filename") or "")
            except DownloadCancelled:
                return DownloadResult(success=False, cancelled=True, file_path=last_filepath["value"], warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
            except DownloadThrottled as exc:
                return DownloadResult(success=False, throttled=True, file_path=last_filepath["value"], error_message=str(exc), warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
            except DiskSpaceError as exc:
                return DownloadResult(success=False, file_path=last_filepath["value"], error_message=str(exc), warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
            except Exception as exc:
                diag = log_cap.combined_diagnostics
                msg = f"{exc}\n{diag}".strip() if diag else str(exc)
                if "already been recorded in the archive" in msg:
                    return DownloadResult(success=True, skipped_archive=True, file_path=last_filepath["value"], warnings=log_cap.warnings), None, log_cap, last_filepath["value"]
                return DownloadResult(success=False, file_path=last_filepath["value"], error_message=msg, warnings=log_cap.warnings), None, log_cap, last_filepath["value"]

            return None, handoff, log_cap, last_filepath["value"]

        want_subs = bool(settings.embed_subtitles) and not is_mp3 and ffmpeg_info is not None
        early_res, handoff, log_cap, last_fp = _run_attempt(enable_subs=want_subs)
        sub_fallback_warning = ""

        # If yt-dlp failed on subtitles (e.g. HTTP 429/404 on auto-captions), retry immediately WITHOUT subtitles
        # reusing all already-downloaded .part/.fXXX video+audio files so the long video is never lost!
        if (
            early_res is not None
            and not early_res.success
            and not early_res.cancelled
            and not early_res.throttled
            and want_subs
            and _is_subtitle_error(early_res.error_message)
        ):
            if on_log:
                on_log(
                    "warning",
                    "Subtitle download failed — retrying video download without failing on captions (preserving downloaded progress).",
                )
            sub_fallback_warning = "Subtitles could not be downloaded; video and audio saved intact."
            early_res, handoff, log_cap, last_fp = _run_attempt(enable_subs=False)

        if early_res is not None:
            # Before giving up on a download failure, check if complete unmerged .fXXX streams already finished!
            if (
                not early_res.success
                and not early_res.cancelled
                and not early_res.throttled
                and ffmpeg_info is not None
                and not is_mp3
                and settings.auto_repair_unmerged
            ):
                recovered = self._try_recover_existing_streams(
                    item, out_dir, settings, ffmpeg_info, cancel_event, on_progress, on_log
                )
                if recovered is not None:
                    return recovered
            return early_res

        # Deferred single-pass FFmpeg merge + subtitle embedding + integrity verification!
        if use_deferred_merge and ffmpeg_info is not None and handoff is not None:
            target_filename = Path(handoff["filename"])
            output_stem_path = target_filename.with_suffix("")
            files_to_merge = list(handoff.get("files_to_merge") or [])
            sub_tracks = _extract_subtitle_tracks(handoff.get("requested_subtitles") or {}, output_stem_path.name)
            if not sub_tracks and want_subs:
                sub_tracks = _collect_existing_subtitle_tracks(output_stem_path.parent, output_stem_path.name)

            if files_to_merge:
                video_p, audio_p, extras = _split_video_and_audio(files_to_merge, ffmpeg_info.path)
            else:
                # Single progressive video file (no separate audio stream needed).
                video_p = target_filename if target_filename.is_file() else (Path(last_fp) if last_fp else None)
                audio_p = None
                extras = []
                # If no subtitles to embed and progressive file is valid, skip redundant remux!
                if video_p and video_p.is_file() and not sub_tracks:
                    pr = probe_media(ffmpeg_info.path, video_p)
                    if pr.readable:
                        return DownloadResult(
                            success=True,
                            file_path=str(video_p),
                            file_size_bytes=video_p.stat().st_size,
                            warning_message=sub_fallback_warning,
                            warnings=log_cap.warnings,
                        )

            if video_p is not None and video_p.is_file():
                def _merge_prog(pct: float, stage: str, cur_s: float, tot_s: float) -> None:
                    if on_progress:
                        detail = (
                            f"{stage} · {int(round(pct))}% ({format_duration(cur_s)} / {format_duration(tot_s)})"
                            if tot_s > 0
                            else stage
                        )
                        on_progress(DownloadProgress(percent=pct, status="processing", filename=str(target_filename), stage=detail))

                mres = merge_streams_with_ffmpeg(
                    ffmpeg_path=ffmpeg_info.path,
                    video_path=video_p,
                    audio_path=audio_p,
                    output_stem_path=output_stem_path,
                    target_container=settings.merge_output_format or "mp4",
                    subtitles=sub_tracks,
                    title_metadata=handoff.get("title") or item.title,
                    fallback_to_mkv=settings.fallback_to_mkv_on_merge_error,
                    faststart_max_mb=settings.faststart_max_mb,
                    min_timeout_minutes=settings.merge_timeout_minutes,
                    keep_subtitle_files=settings.keep_subtitle_files,
                    extra_cleanup_files=extras,
                    cancel_event=cancel_event,
                    on_progress=_merge_prog,
                    on_log=on_log,
                )
                if mres.cancelled:
                    return DownloadResult(success=False, cancelled=True, error_message=mres.error_message, warnings=log_cap.warnings)
                if mres.success:
                    notes = [n for n in (sub_fallback_warning, mres.subtitles_skipped_warning) if n]
                    if mres.used_fallback_container:
                        notes.append(f"Saved as {mres.container.upper()} (MP4 mux incompatible)")
                    return DownloadResult(
                        success=True,
                        file_path=mres.output_path,
                        file_size_bytes=mres.file_size_bytes,
                        embedded_subtitle_count=mres.embedded_subtitle_count,
                        warning_message=" · ".join(notes),
                        warnings=log_cap.warnings,
                    )
                return DownloadResult(
                    success=False,
                    file_path=str(video_p),
                    error_message=mres.error_message,
                    warnings=log_cap.warnings,
                )

        # Standard / MP3 / mocked factory completion path
        if any("already been recorded in the archive" in w for w in log_cap.warnings):
            return DownloadResult(success=True, skipped_archive=True, file_path=last_fp, warnings=log_cap.warnings)

        if log_cap.errors and not last_fp:
            return DownloadResult(success=False, error_message=log_cap.combined_diagnostics, warnings=log_cap.warnings)

        final_path = last_fp
        if final_path:
            p = Path(final_path)
            if not p.exists():
                desired_ext = ".mp3" if is_mp3 else f".{settings.merge_output_format}"
                candidate = p.with_suffix(desired_ext)
                if candidate.exists():
                    final_path = str(candidate)

        file_size = 0
        if final_path:
            try:
                fp = Path(final_path)
                if fp.exists():
                    file_size = fp.stat().st_size
            except OSError:
                file_size = 0

        return DownloadResult(
            success=True,
            file_path=final_path,
            file_size_bytes=file_size,
            warning_message=sub_fallback_warning,
            warnings=log_cap.warnings,
        )
