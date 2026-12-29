"""Generate assets/demos/workflow_demo.gif directly from genuine app screenshots.

Uses Pillow to resize and quantize the 7 running-app screenshots captured in
`docs/screenshots/` into a crisp, lightweight looping demo GIF with clean
Obsidian Precision caption strips.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SHOTS_DIR = ROOT / "docs" / "screenshots"
OUT_GIF = ROOT / "assets" / "demos" / "workflow_demo.gif"

SLIDES = [
    ("01_dashboard.png", "1 / 7  ·  Dashboard — Paste any YouTube playlist or video URL"),
    ("02_playlist_analysis.png", "2 / 7  ·  Playlist Analysis — Preview metadata, count & total duration"),
    ("03_video_selection.png", "3 / 7  ·  Video Selection — Search, filter & preserve original ordering"),
    ("04_active_queue.png", "4 / 7  ·  Active Queue — 1-request safe mode & Smart Recovery banner"),
    ("05_completion.png", "5 / 7  ·  Completion — Verified single-pass FFmpeg merge & subtitles"),
    ("06_history.png", "6 / 7  ·  History — Offline SQLite records synced with archive.txt"),
    ("07_settings.png", "7 / 7  ·  Settings — Subtitles, buffer, cookies, battery & startup resume"),
]

TARGET_W = 960
CAPTION_H = 44


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).is_file():
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                pass
    return ImageFont.load_default()


def build_gif() -> Path:
    font = _load_font(17)
    frames: list[Image.Image] = []
    durations: list[int] = []

    for filename, caption in SLIDES:
        img_path = SHOTS_DIR / filename
        if not img_path.is_file():
            raise FileNotFoundError(f"Missing screenshot: {img_path}")
        raw = Image.open(img_path).convert("RGB")
        ratio = TARGET_W / raw.width
        target_h = int(round(raw.height * ratio))
        resized = raw.resize((TARGET_W, target_h), Image.Resampling.LANCZOS)

        canvas = Image.new("RGB", (TARGET_W, target_h + CAPTION_H), (13, 15, 18))
        canvas.paste(resized, (0, 0))

        draw = ImageDraw.Draw(canvas)
        # Subtle top separator & accent bar matching Obsidian Precision (#E11D48)
        draw.rectangle([0, target_h, TARGET_W, target_h + 2], fill=(225, 29, 72))
        bbox = draw.textbbox((0, 0), caption, font=font)
        text_h = bbox[3] - bbox[1]
        draw.text((22, target_h + (CAPTION_H - text_h) // 2), caption, fill=(226, 232, 240), font=font)

        # Quantize per-frame cleanly to keep GIF crisp and compact on GitHub
        quant = canvas.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        frames.append(quant)
        durations.append(2300)

    OUT_GIF.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        OUT_GIF,
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=0,
        optimize=True,
    )
    size_kb = OUT_GIF.stat().st_size / 1024
    print(f"Wrote {OUT_GIF} ({len(frames)} frames, {size_kb:.1f} KB)")
    return OUT_GIF


if __name__ == "__main__":
    build_gif()
