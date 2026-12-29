# Third-Party Notices

**YouTube Playlist Downloader** itself is licensed under the [MIT License](LICENSE). Packaged builds and development workflows include or depend on the third-party components listed below, each remaining governed by its own license.

## Runtime Dependencies (verified from installed `.venv` metadata)

| Component | Version | License | Source |
| :--- | :--- | :--- | :--- |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | `2026.12.12` | Unlicense | https://github.com/yt-dlp/yt-dlp |
| [yt-dlp-ejs](https://github.com/yt-dlp/ejs) | `0.9.0` | Unlicense AND MIT AND ISC | https://github.com/yt-dlp/ejs |
| [PySide6](https://pyside.org) / Qt 6 | `6.12.1` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| [shiboken6](https://pyside.org) | `6.12.1` | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | https://pyside.org |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | `0.8.2` | BSD-2-Clause | https://github.com/imageio/imageio-ffmpeg |
| FFmpeg (bundled binary via `imageio-ffmpeg`) | `win-x86_64` | LGPL-2.1+ / GPL-2.0+ (depending on build flags) | https://ffmpeg.org |

## Build & Testing Dependencies

| Component | Version | License | Source |
| :--- | :--- | :--- | :--- |
| [PyInstaller](https://pyinstaller.org) | `6.22.3` | GPLv2-or-later with bootloader exception | https://pyinstaller.org |
| [pytest](https://docs.pytest.org) | `9.2.0` | MIT | https://docs.pytest.org |

## Notes

- An SPDX 2.3 Software Bill of Materials (`sbom.spdx.json`) can be generated reproducibly at any time with `python packaging/generate_sbom.py` and is attached to automated GitHub Releases.
- Qt / PySide6 libraries are linked dynamically inside the PyInstaller bundle.
- For full license texts, refer to each upstream repository linked above.
