"""Shared helper utilities for secondary workspace views."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices


def _open_path(path_str: str) -> None:
    if not path_str:
        return
    p = Path(path_str)
    target = p if p.is_dir() else p.parent
    if target.exists():
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
