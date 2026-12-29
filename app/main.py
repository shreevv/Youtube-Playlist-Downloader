"""Application entry point supporting normal GUI & silent battery-efficient --background mode."""

from __future__ import annotations

import logging
from pathlib import Path
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from app import __app_name__, __version__
from app.config import configure_logging, get_app_dir, get_db_path
from app.database import Database
from app.power_startup import (
    SingleInstanceGuard,
    is_on_battery,
    set_background_process_priority,
    sync_startup_registration,
)
from app.queue_manager import QueueManager
from app.ui.main_window import MainWindow
from app.ui.theme import DARK_STYLESHEET

logger = logging.getLogger("yt_downloader.main")


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    background_mode = "--background" in args

    configure_logging()

    app = QApplication(sys.argv)
    app.setApplicationName(__app_name__)
    app.setApplicationVersion(__version__)

    for base in (get_app_dir(), Path(__file__).resolve().parent.parent):
        icon_p = base / "assets" / "app_icon.ico"
        if icon_p.is_file():
            app.setWindowIcon(QIcon(str(icon_p)))
            break

    # Prevent duplicate background processes; if user launches GUI while background runs, surface it.
    guard = SingleInstanceGuard()
    if guard.try_notify_existing(send_show=(not background_mode)):
        logger.info("Existing instance already running; forwarded show=%s.", not background_mode)
        return 0
    guard.start_listening()

    db = Database(get_db_path())
    settings = db.load_settings()

    if background_mode or (settings.battery_saver_mode and is_on_battery()):
        set_background_process_priority()

    qm = QueueManager(
        db=db,
        auto_resume_on_boot=background_mode,
        manage_startup=True,
    )

    if background_mode and not qm.has_boot_work:
        # Nothing paused, unfinished, or failed — unregister startup entry and exit immediately!
        logger.info("Background startup check: no unfinished downloads. Exiting immediately.")
        sync_startup_registration(qm.settings, db.get_queue_stats())
        qm.shutdown()
        guard.close()
        db.close()
        return 0

    # Lazy GUI construction: in silent --background mode we don't allocate any window or GPU surfaces!
    window_holder: dict[str, MainWindow | None] = {"win": None}

    def _show_gui() -> None:
        win = window_holder["win"]
        if win is None:
            app.setStyle("Fusion")
            app.setFont(QFont("Segoe UI", 10))
            app.setStyleSheet(DARK_STYLESHEET)
            win = MainWindow(queue_manager=qm)
            window_holder["win"] = win
            app.setQuitOnLastWindowClosed(True)
        win.showNormal()
        win.raise_()
        win.activateWindow()
        qm.set_ui_visible(True)

    guard.show_requested.connect(_show_gui)

    def _on_background_idle() -> None:
        # If running silently without a window, close immediately so zero background resources linger!
        if window_holder["win"] is None or not window_holder["win"].isVisible():
            logger.info("Background queue finished or halted; exiting cleanly to save battery.")
            qm.shutdown()
            app.quit()

    qm.background_idle.connect(_on_background_idle)

    if background_mode:
        app.setQuitOnLastWindowClosed(False)
        qm.set_ui_visible(False)
        settle_s = max(0, int(qm.settings.startup_delay_seconds))
        logger.info(
            "Silent background mode active: resuming unfinished downloads in %ds (zero UI).",
            settle_s,
        )
        # Single-shot timer (zero polling) gives Windows time to reconnect Wi-Fi after restart.
        QTimer.singleShot(settle_s * 1000, qm.start_background_resume)
    else:
        _show_gui()

    exit_code = app.exec()
    qm.shutdown()
    guard.close()
    db.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
