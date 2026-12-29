"""Deferred single-pass FFmpeg hook helpers & downloaded stream discovery."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.recovery import SubtitleTrack, probe_media, subtitle_track_from_path


def _best_thumbnail_url(obj: dict[str, Any], video_id: str = "") -> str:
    """Pick a reasonable thumbnail URL (medium/high, never oversized) from yt-dlp info."""
    direct = str(obj.get("thumbnail") or "").strip()
    if direct.startswith("http"):
        return direct
    thumbs = obj.get("thumbnails") or []
    if isinstance(thumbs, list) and thumbs:
        # Prefer width around 320-640px for fast, crisp previews.
        scored = [
            t for t in thumbs if isinstance(t, dict) and str(t.get("url") or "").startswith("http")
        ]
        if scored:
            scored.sort(key=lambda t: abs(int(t.get("width") or 480) - 480))
            return str(scored[0]["url"])
    if video_id and len(video_id) >= 6:
        return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
    return ""


def _make_entry_url(entry: dict[str, Any]) -> str:
    raw_url = str(entry.get("url") or entry.get("webpage_url") or "").strip()
    if raw_url.startswith("http://") or raw_url.startswith("https://"):
        return raw_url
    vid = str(entry.get("id") or raw_url).strip()
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    return raw_url


def _make_deferred_ydl_class() -> type[Any]:
    """Create a YoutubeDL subclass that hands off downloaded streams & subs to our single-pass muxer."""
    import yt_dlp  # type: ignore

    class _DeferredMergeYDL(yt_dlp.YoutubeDL):
        def __init__(self, params: dict[str, Any]) -> None:
            super().__init__(params)
            self.captured_handoff: dict[str, Any] | None = None

        def post_process(self, filename: str, info: dict[str, Any], files_to_move: Any = None) -> dict[str, Any]:
            self.captured_handoff = {
                "filename": filename,
                "files_to_merge": list(info.get("__files_to_merge") or []),
                "requested_subtitles": dict(info.get("requested_subtitles") or {}),
                "title": str(info.get("title") or ""),
                "ext": str(info.get("ext") or ""),
                "duration": info.get("duration"),
            }
            info["filepath"] = filename
            return info

    return _DeferredMergeYDL


def _default_ydl_factory(opts: dict[str, Any]) -> Any:
    import yt_dlp  # type: ignore

    return yt_dlp.YoutubeDL(opts)


def _deferred_ydl_factory(opts: dict[str, Any]) -> Any:
    cls = _make_deferred_ydl_class()
    return cls(opts)


def _extract_subtitle_tracks(requested_subtitles: dict[str, Any], stem: str) -> list[SubtitleTrack]:
    tracks: list[SubtitleTrack] = []
    for lang, sub_info in (requested_subtitles or {}).items():
        if not isinstance(sub_info, dict):
            continue
        fp = sub_info.get("filepath")
        if not fp:
            continue
        p = Path(fp)
        if not p.is_file() or p.stat().st_size == 0:
            continue
        if p.suffix.lower() not in {".srt", ".vtt", ".ass", ".ssa", ".ttml", ".lrc"}:
            continue
        inferred = subtitle_track_from_path(p, stem=stem)
        if lang and inferred.lang_code == "und":
            from app.media_recovery import normalize_iso639

            code, label = normalize_iso639(str(lang))
            inferred.lang_code = code
            inferred.title = str(sub_info.get("name") or label)
        elif sub_info.get("name"):
            inferred.title = str(sub_info.get("name"))
        tracks.append(inferred)
    return tracks


def _collect_existing_subtitle_tracks(out_dir: Path, stem: str) -> list[SubtitleTrack]:
    tracks: list[SubtitleTrack] = []
    if not out_dir.exists() or not stem:
        return tracks
    for entry in out_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.suffix.lower() in {".srt", ".vtt", ".ass", ".ssa"} and entry.name.startswith(stem + "."):
            tracks.append(subtitle_track_from_path(entry, stem=stem))
    return sorted(tracks, key=lambda t: t.path.name.lower())


def _split_video_and_audio(files: list[str], ffmpeg_path: str) -> tuple[Path | None, Path | None, list[Path]]:
    """Identify primary video stream, primary audio stream, and any extra files."""
    video_candidates: list[Path] = []
    audio_candidates: list[Path] = []
    for raw in files:
        p = Path(raw)
        if not p.is_file():
            continue
        pr = probe_media(ffmpeg_path, p)
        if pr.has_video:
            video_candidates.append(p)
        elif pr.has_audio:
            audio_candidates.append(p)
        else:
            ext = p.suffix.lower()
            if ext in {".m4a", ".opus", ".ogg", ".aac", ".weba"}:
                audio_candidates.append(p)
            else:
                video_candidates.append(p)

    video_candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    audio_candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
    video_p = video_candidates[0] if video_candidates else None
    audio_p = audio_candidates[0] if audio_candidates else None
    extras = video_candidates[1:] + audio_candidates[1:]
    return video_p, audio_p, extras
