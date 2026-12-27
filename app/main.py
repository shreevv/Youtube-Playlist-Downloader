"""Application entry point for YouTube Playlist Downloader."""

from __future__ import annotations

from pathlib import Path
import sys

from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from app import __app_name__, __version__
from app.config import configure_logging, get_app_dir, get_db_path
from app.database import Database
from app.queue_manager import QueueManager
from app.ui.main_window import MainWindow
from app.ui.theme import DARK_STYLESHEET


def main() -> int:
    configure_logging()

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)
    for base in (get_app_dir(), Path(__file__).resolve().parent.parent):
        icon_p = base / "assets" / "app_icon.ico"
        if icon_p.is_file():
            app.setWindowIcon(QIcon(str(icon_p)))
            break
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(DARK_STYLESHEET)

    db = Database(get_db_path())
    queue_manager = QueueManager(db=db)
    window = MainWindow(queue_manager=queue_manager)
    window.show()

    exit_code = app.exec()
    db.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
