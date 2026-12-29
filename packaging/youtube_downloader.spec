# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for YouTube Playlist Downloader (Windows).

Build with:
    powershell -ExecutionPolicy Bypass -File packaging/build_exe.ps1
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

datas = []
binaries = []
hiddenimports = []

# Collect yt-dlp extractors and offline JS challenge solver scripts (yt-dlp-ejs).
yt_datas, yt_bins, yt_hidden = collect_all("yt_dlp")
datas += yt_datas
binaries += yt_bins
hiddenimports += yt_hidden

try:
    ejs_datas, ejs_bins, ejs_hidden = collect_all("yt_dlp_ejs")
    datas += ejs_datas
    binaries += ejs_bins
    hiddenimports += ejs_hidden
except Exception:
    pass

# Bundle imageio-ffmpeg binary so merging & MP3 extraction work offline out of the box.
try:
    import imageio_ffmpeg

    ff_exe = Path(imageio_ffmpeg.get_ffmpeg_exe())
    if ff_exe.is_file():
        binaries.append((str(ff_exe), "imageio_ffmpeg/binaries"))
    datas += collect_data_files("imageio_ffmpeg")
    hiddenimports += collect_submodules("imageio_ffmpeg")
except Exception:
    pass

block_cipher = None

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "matplotlib",
        "numpy",
        "scipy",
        "pandas",
        "pytest",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DExtras",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtQuick",
        "PySide6.QtQuickWidgets",
        "PySide6.QtQml",
        "PySide6.QtDesigner",
        "PySide6.QtSql",
        "PySide6.QtBluetooth",
        "PySide6.QtNfc",
        "PySide6.QtPositioning",
        "PySide6.QtSensors",
        "PySide6.QtSerialPort",
        "PySide6.QtWebSockets",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="YouTubeDownloader",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    icon=str(ROOT / "assets" / "app_icon.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
