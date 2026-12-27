"""Real end-to-end FFmpeg tests for single-pass merging, subtitle embedding & recovery."""

from __future__ import annotations

from pathlib import Path
import subprocess

from app.downloader import find_ffmpeg
from app.media_recovery import (
    check_disk_space,
    discover_unmerged_groups,
    merge_streams_with_ffmpeg,
    normalize_iso639,
    probe_media,
    repair_unmerged_group,
    subtitle_track_from_path,
)


def _make_sample_video_and_audio(ffmpeg_path: str, video_p: Path, audio_p: Path, vcodec: str = "libx264", acodec: str = "aac") -> None:
    v_args = [ffmpeg_path, "-y", "-f", "lavfi", "-i", "color=c=navy:s=320x240:d=2", "-c:v", vcodec]
    if vcodec == "libx264":
        v_args.extend(["-pix_fmt", "yuv420p"])
    else:
        v_args.extend(["-b:v", "120k"])
    v_args.append(str(video_p))
    subprocess.run(v_args, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(
        [ffmpeg_path, "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", acodec, str(audio_p)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_normalize_iso639_and_disk_space(tmp_path: Path) -> None:
    assert normalize_iso639("en-US") == ("eng", "en-US")
    assert normalize_iso639("hi") == ("hin", "hi")
    tr = subtitle_track_from_path(tmp_path / "001 - Demo [abc].es.srt", stem="001 - Demo [abc]")
    assert tr.lang_code == "spa"
    ok, free_b, _ = check_disk_space(tmp_path, 1024)
    assert ok is True
    assert free_b > 0


def test_discover_and_repair_unmerged_mp4_with_embedded_subtitle(tmp_path: Path) -> None:
    ff = find_ffmpeg()
    assert ff is not None

    stem = "001 - Long Lecture [vid123]"
    video_p = tmp_path / f"{stem}.f137.mp4"
    audio_p = tmp_path / f"{stem}.f140.m4a"
    sub_p = tmp_path / f"{stem}.en.vtt"
    _make_sample_video_and_audio(ff.path, video_p, audio_p)
    sub_p.write_text("WEBVTT\n\n00:00:00.100 --> 00:00:01.900\nEmbedded subtitle test!\n", encoding="utf-8")

    # Also drop an incomplete download group that must NOT be merged.
    (tmp_path / "002 - Partial [p456].f137.mp4.part").write_bytes(b"partial-data")

    groups = discover_unmerged_groups(tmp_path, ffmpeg_path=ff.path)
    assert len(groups) == 2

    ready = [g for g in groups if g.is_complete_pair]
    partial = [g for g in groups if g.partial_files]
    assert len(ready) == 1
    assert len(ready[0].subtitle_files) == 1
    assert len(partial) == 1

    # Partial group must refuse merge safely and keep .part file untouched.
    refused = repair_unmerged_group(partial[0], ffmpeg_path=ff.path)
    assert refused.success is False
    assert (tmp_path / "002 - Partial [p456].f137.mp4.part").exists()

    # Complete pair merges in one pass, embeds subtitle, verifies & cleans up intermediates.
    progress_seen: list[float] = []
    res = repair_unmerged_group(
        ready[0],
        ffmpeg_path=ff.path,
        target_container="mp4",
        on_progress=lambda pct, _stage, _cur, _tot: progress_seen.append(pct),
    )
    assert res.success is True, res.error_message
    assert res.embedded_subtitle_count == 1
    assert Path(res.output_path).is_file()
    assert not video_p.exists()
    assert not audio_p.exists()
    assert not sub_p.exists()
    assert 100.0 in progress_seen

    probe = probe_media(ff.path, res.output_path)
    assert probe.readable is True
    assert probe.has_video is True
    assert probe.has_audio is True
    assert probe.has_subtitle is True
    assert probe.duration_seconds >= 1.8


def test_corrupt_subtitle_falls_back_without_losing_video_and_audio(tmp_path: Path) -> None:
    ff = find_ffmpeg()
    assert ff is not None

    stem = "003 - Corrupt Sub [sub999]"
    video_p = tmp_path / f"{stem}.f248.webm"
    audio_p = tmp_path / f"{stem}.f251.webm"
    bad_sub = tmp_path / f"{stem}.en.srt"
    _make_sample_video_and_audio(ff.path, video_p, audio_p, vcodec="libvpx-vp9", acodec="libopus")
    bad_sub.write_bytes(b"\x00\x01\x02not-a-real-subtitle-file\xff\xfe")

    res = merge_streams_with_ffmpeg(
        ffmpeg_path=ff.path,
        video_path=video_p,
        audio_path=audio_p,
        output_stem_path=tmp_path / stem,
        target_container="mkv",
        subtitles=[subtitle_track_from_path(bad_sub, stem=stem)],
        fallback_to_mkv=True,
    )
    assert res.success is True, res.error_message
    assert Path(res.output_path).is_file()
    assert res.embedded_subtitle_count == 0
    assert "subtitles could not be embedded" in res.subtitles_skipped_warning.lower()
    assert bad_sub.exists()  # sidecar preserved because embedding failed
    probe = probe_media(ff.path, res.output_path)
    assert probe.has_video and probe.has_audio
