"""Generate crisp vector-rendered application icon (.svg/.png/.ico), README banner & social preview."""

from __future__ import annotations

import os
from pathlib import Path
import struct

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#181C26"/>
      <stop offset="100%" stop-color="#0C0E13"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#F43F5E"/>
      <stop offset="100%" stop-color="#BE123C"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="54" fill="url(#bg)" stroke="#2B3242" stroke-width="6"/>
  <rect x="44" y="54" width="168" height="108" rx="28" fill="url(#accent)"/>
  <polygon points="108,82 158,108 108,134" fill="#FFFFFF"/>
  <path d="M128 170 v34 M108 188 l20 19 20 -19" fill="none" stroke="#E2E8F0" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>
  <rect x="78" y="216" width="100" height="9" rx="4.5" fill="#10B981"/>
</svg>
"""


def _write_png_ico(png_blobs: list[tuple[int, bytes]], out_path: Path) -> None:
    """Write a standard multi-resolution Windows ICO containing PNG frames."""
    count = len(png_blobs)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = bytearray()
    payload = bytearray()
    for size, blob in png_blobs:
        w = 0 if size >= 256 else size
        h = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(blob), offset)
        payload += blob
        offset += len(blob)
    out_path.write_bytes(header + bytes(entries) + bytes(payload))


def _qimage_to_png_bytes(img: QImage) -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def _load_fonts() -> None:
    for fp in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\seguisb.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if Path(fp).exists():
            QFontDatabase.addApplicationFont(fp)


def generate_icons() -> None:
    svg_path = ASSETS / "app_icon.svg"
    svg_path.write_text(ICON_SVG, encoding="utf-8")

    renderer = QSvgRenderer(QByteArray(ICON_SVG.encode("utf-8")))
    png_blobs: list[tuple[int, bytes]] = []
    for sz in (16, 24, 32, 48, 64, 128, 256):
        img = QImage(sz, sz, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(p)
        p.end()
        if sz == 256:
            img.save(str(ASSETS / "app_icon.png"), "PNG")
        png_blobs.append((sz, _qimage_to_png_bytes(img)))

    _write_png_ico(png_blobs, ASSETS / "app_icon.ico")


def generate_banner(width: int, height: int, out_path: Path, is_social: bool = False) -> None:
    img = QImage(width, height, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

    # Background obsidian gradient (subtle, restrained)
    grad = QLinearGradient(0, 0, width, height)
    grad.setColorAt(0.0, QColor("#0B0D12"))
    grad.setColorAt(1.0, QColor("#121620"))
    p.fillRect(0, 0, width, height, grad)

    # Subtle hairline grid accents
    p.setPen(QPen(QColor(255, 255, 255, 10), 1))
    step = 64
    for x in range(0, width, step):
        p.drawLine(x, 0, x, height)
    for y in range(0, height, step):
        p.drawLine(0, y, width, y)

    # Subtle border
    p.setPen(QPen(QColor("#232938"), 2))
    p.drawRoundedRect(1, 1, width - 2, height - 2, 16 if not is_social else 0, 16 if not is_social else 0)

    # Render brand icon on the left
    icon_sz = 128 if is_social else 96
    icon_x = 84
    icon_y = (height - icon_sz) // 2 - (28 if is_social else 0)
    renderer = QSvgRenderer(QByteArray(ICON_SVG.encode("utf-8")))
    renderer.render(p, QRectF(icon_x, icon_y, icon_sz, icon_sz))

    text_x = icon_x + icon_sz + 40
    title_y = icon_y + (52 if is_social else 42)
    title_font = QFont("Segoe UI", 42 if is_social else 34, QFont.Weight.Bold)
    p.setFont(title_font)
    p.setPen(QColor("#F8FAFC"))
    p.drawText(text_x, title_y, "YouTube Playlist Downloader")

    sub_font = QFont("Segoe UI", 18 if is_social else 15)
    p.setFont(sub_font)
    p.setPen(QColor("#94A3B8"))
    sub_line = "Offline Windows desktop utility for sequential playlist downloads, embedded subtitles & safe recovery."
    p.drawText(QRectF(text_x, title_y + 16, width - text_x - 72, 70), Qt.TextFlag.TextWordWrap, sub_line)

    # Restrained feature pills
    pills = ["1-Request Safe Mode", "Embedded Subtitles", "Single-Pass FFmpeg", "Offline SQLite"]
    px = text_x
    py = title_y + (96 if is_social else 76)
    pill_font = QFont("Segoe UI", 12, QFont.Weight.DemiBold)
    p.setFont(pill_font)
    for label in pills:
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(label)
        pw = tw + 26
        rect = QRectF(px, py, pw, 32)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.fillPath(path, QColor("#181E2B"))
        p.setPen(QPen(QColor("#2A3448"), 1))
        p.drawPath(path)
        p.setPen(QColor("#CBD5E1"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
        px += pw + 12

    # Decorative right-side minimal queue card silhouette (subtle product cue)
    if is_social:
        card_rect = QRectF(84, height - 154, width - 168, 96)
        cpath = QPainterPath()
        cpath.addRoundedRect(card_rect, 14, 14)
        p.fillPath(cpath, QColor("#131823"))
        p.setPen(QPen(QColor("#252C3D"), 1))
        p.drawPath(cpath)

        p.setFont(QFont("Consolas", 13, QFont.Weight.Bold))
        p.setPen(QColor("#10B981"))
        p.drawText(int(card_rect.left() + 28), int(card_rect.top() + 38), "● 001  Completed · Subtitles embedded")
        p.setPen(QColor("#60A5FA"))
        p.drawText(int(card_rect.left() + 420), int(card_rect.top() + 38), "● 002  Merging · 64% live progress")
        p.setPen(QColor("#F59E0B"))
        p.drawText(int(card_rect.left() + 810), int(card_rect.top() + 38), "● 003  Waiting")

        bar_bg = QRectF(card_rect.left() + 28, card_rect.top() + 58, card_rect.width() - 56, 8)
        bp = QPainterPath()
        bp.addRoundedRect(bar_bg, 4, 4)
        p.fillPath(bp, QColor("#0B0D12"))
        bar_fg = QRectF(bar_bg.left(), bar_bg.top(), bar_bg.width() * 0.68, 8)
        fp = QPainterPath()
        fp.addRoundedRect(bar_fg, 4, 4)
        p.fillPath(fp, QColor("#E11D48"))

    p.end()
    img.save(str(out_path), "PNG")


def main() -> None:
    app = QApplication.instance() or QApplication([])
    ASSETS.mkdir(parents=True, exist_ok=True)
    _load_fonts()
    generate_icons()
    generate_banner(1280, 320, ASSETS / "banner.png", is_social=False)
    generate_banner(1280, 640, ASSETS / "social_preview.png", is_social=True)
    print("Generated assets in", ASSETS)


if __name__ == "__main__":
    main()
