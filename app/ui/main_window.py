"""Obsidian Precision PySide6 main window shell coordinating focused mixins."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.config import get_app_dir, resolve_download_dir
from app.engine import find_ffmpeg, find_js_runtime, has_ejs_solver
from app.models import ExtractedPlaylist
from app.queue import QueueManager
from app.thumbnails import ThumbnailLoader
from app.ui.icons import make_icon, make_icon_size, render_svg_pixmap
from app.ui.shell.analysis import AnalysisMixin
from app.ui.shell.pages import PagesBuilderMixin
from app.ui.shell.queue_presentation import QueuePresentationMixin
from app.ui.views import HistoryView, PlaylistsView, RepairAndTrafficView, SettingsView
from app.ui.widgets import QueueItemWidget, SelectableVideoRow, StatusPill

PAGE_DASHBOARD = 0
PAGE_ANALYZE = 1
PAGE_QUEUE = 2
PAGE_HISTORY = 3
PAGE_PLAYLISTS = 4
PAGE_REPAIR = 5
PAGE_SETTINGS = 6

_PAGE_META = {
    PAGE_DASHBOARD: ("Dashboard", "Paste a URL to analyze, preview, or start sequential downloads"),
    PAGE_ANALYZE: ("Playlist Analysis", "Inspect metadata, select videos, and preserve original ordering"),
    PAGE_QUEUE: ("Download Queue", "Strictly 1 video & 1 HTTP request at a time with single-pass FFmpeg merge"),
    PAGE_HISTORY: ("Download History", "Local SQLite records synced with archive.txt"),
    PAGE_PLAYLISTS: ("Tracked Playlists", "Watch Mode — polite sequential auto-updates for newly added videos"),
    PAGE_REPAIR: ("Repair & Recovery", "Merge leftover unmerged streams and inspect traffic events"),
    PAGE_SETTINGS: ("Settings", "Offline configuration for paths, subtitles, traffic protection & cookies"),
}


def _find_icon_path() -> Path | None:
    for base in (get_app_dir(), Path(__file__).resolve().parent.parent.parent):
        candidate = base / "assets" / "app_icon.ico"
        if candidate.is_file():
            return candidate
    return None


class MainWindow(PagesBuilderMixin, AnalysisMixin, QueuePresentationMixin, QMainWindow):
    """Commercial-grade dark desktop shell implementing Obsidian Precision."""

    def __init__(self, queue_manager: QueueManager, load_thumbnails: bool = True) -> None:
        super().__init__()
        self.qm = queue_manager
        self.setWindowTitle("YouTube Playlist Downloader")
        self.resize(1280, 800)
        self.setMinimumSize(1000, 680)
        icon_path = _find_icon_path()
        if icon_path:
            self.setWindowIcon(QIcon(str(icon_path)))

        self._filter_mode = "all"
        self._item_widgets: dict[int, QueueItemWidget] = {}
        self._dash_widgets: dict[int, QueueItemWidget] = {}
        self._selectable_rows: list[SelectableVideoRow] = []
        self._current_analysis: ExtractedPlaylist | None = None
        self.thumb_loader = ThumbnailLoader(parent=self, enabled=load_thumbnails)

        self._build_ui()
        self._connect_signals()
        self._setup_shortcuts()
        self.refresh_queue()
        self._sync_initial_status()
        self._log_startup_diagnostics()

    def _log_startup_diagnostics(self) -> None:
        self._append_log("info", "Application started. Obsidian Precision UI ready.")
        ff = find_ffmpeg(self.qm.settings.ffmpeg_path)
        if ff:
            self._append_log("info", f"FFmpeg detected ({ff.source}): {ff.path}")
        else:
            self._append_log("warning", "FFmpeg not detected — configure in Settings for merging / MP3.")
        js_rt = find_js_runtime()
        if js_rt and has_ejs_solver():
            self._append_log("info", f"Offline JS challenge solver ready ({next(iter(js_rt))} + yt-dlp-ejs).")
        else:
            self._append_log("warning", "Offline JS solver incomplete (node/deno + yt-dlp-ejs recommended).")

    def _build_ui(self) -> None:
        root_widget = QWidget()
        self.setCentralWidget(root_widget)
        shell = QHBoxLayout(root_widget)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # ---- Left Sidebar Rail (220px, Obsidian Precision) ----
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(12, 16, 12, 14)
        sb.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(render_svg_pixmap("brand", size=28))
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        bt = QLabel("YouTube Playlist")
        bt.setStyleSheet("font-size: 13px; font-weight: 700; color: #F1F5F9;")
        bs = QLabel(f"Downloader · v{__version__}")
        bs.setStyleSheet("font-size: 11px; color: #64748B;")
        brand_text.addWidget(bt)
        brand_text.addWidget(bs)
        brand_row.addWidget(logo)
        brand_row.addLayout(brand_text, stretch=1)
        sb.addLayout(brand_row)
        sb.addSpacing(16)

        nav_lbl = QLabel("WORKSPACE")
        nav_lbl.setObjectName("sectionLabel")
        nav_lbl.setContentsMargins(8, 0, 0, 4)
        sb.addWidget(nav_lbl)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[int, QPushButton] = {}
        nav_specs = [
            (PAGE_DASHBOARD, "Dashboard", "dashboard"),
            (PAGE_ANALYZE, "Analyze", "analyze"),
            (PAGE_QUEUE, "Queue", "queue"),
            (PAGE_HISTORY, "History", "history"),
            (PAGE_PLAYLISTS, "Playlists", "playlists"),
            (PAGE_REPAIR, "Repair", "repair"),
        ]
        for idx, text, icon_name in nav_specs:
            btn = QPushButton(f"  {text}")
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.setIcon(make_icon(icon_name, "#94A3B8", 16))
            btn.setIconSize(make_icon_size(16))
            btn.clicked.connect(lambda _=False, p=idx: self.switch_page(p))
            self._nav_group.addButton(btn)
            self._nav_buttons[idx] = btn
            sb.addWidget(btn)

        sb.addStretch(1)

        settings_nav = QPushButton("  Settings")
        settings_nav.setObjectName("navButton")
        settings_nav.setCheckable(True)
        settings_nav.setIcon(make_icon("settings", "#94A3B8", 16))
        settings_nav.setIconSize(make_icon_size(16))
        settings_nav.clicked.connect(lambda: self.switch_page(PAGE_SETTINGS))
        self._nav_group.addButton(settings_nav)
        self._nav_buttons[PAGE_SETTINGS] = settings_nav
        sb.addWidget(settings_nav)
        sb.addSpacing(8)

        safety_card = QFrame()
        safety_card.setObjectName("safetyFooter")
        sc = QHBoxLayout(safety_card)
        sc.setContentsMargins(10, 8, 10, 8)
        sc.setSpacing(8)
        s_icon = QLabel()
        s_icon.setPixmap(render_svg_pixmap("shield", "#10B981", 16))
        sc.addWidget(s_icon)
        sc_col = QVBoxLayout()
        sc_col.setSpacing(0)
        s_top = QLabel("1 request/time")
        s_top.setStyleSheet("font-size: 11px; font-weight: 600; color: #E2E8F0;")
        self.sidebar_buf_lbl = QLabel(f"{self.qm.settings.stream_buffer_mb} MB buf · Smart Recovery")
        self.sidebar_buf_lbl.setStyleSheet("font-size: 10px; color: #64748B;")
        sc_col.addWidget(s_top)
        sc_col.addWidget(self.sidebar_buf_lbl)
        sc.addLayout(sc_col, stretch=1)
        sb.addWidget(safety_card)

        shell.addWidget(sidebar)

        # ---- Right Main Area ----
        right = QWidget()
        right_col = QVBoxLayout(right)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        # Top Context Header
        top_header = QFrame()
        top_header.setObjectName("topHeader")
        top_header.setFixedHeight(58)
        th = QHBoxLayout(top_header)
        th.setContentsMargins(24, 0, 20, 0)
        th.setSpacing(12)

        page_col = QVBoxLayout()
        page_col.setContentsMargins(0, 8, 0, 8)
        page_col.setSpacing(1)
        self.page_title_lbl = QLabel("Dashboard")
        self.page_title_lbl.setObjectName("pageTitle")
        self.page_sub_lbl = QLabel(_PAGE_META[PAGE_DASHBOARD][1])
        self.page_sub_lbl.setObjectName("subtleText")
        page_col.addWidget(self.page_title_lbl)
        page_col.addWidget(self.page_sub_lbl)
        th.addLayout(page_col, stretch=1)

        self.sub_badge = QLabel(self._format_sub_badge())
        self.sub_badge.setObjectName("chipBadge")
        self.sub_badge.setFixedHeight(24)
        self.sub_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        th.addWidget(self.sub_badge, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.header_status_pill = StatusPill("Ready")
        th.addWidget(self.header_status_pill, alignment=Qt.AlignmentFlag.AlignVCenter)

        self.toggle_log_btn = QPushButton("Live log")
        self.toggle_log_btn.setObjectName("ghostButton")
        self.toggle_log_btn.setIcon(make_icon("terminal", "#94A3B8", 14))
        self.toggle_log_btn.setIconSize(make_icon_size(14))
        self.toggle_log_btn.setCheckable(True)
        self.toggle_log_btn.toggled.connect(self._toggle_log_drawer)
        th.addWidget(self.toggle_log_btn, alignment=Qt.AlignmentFlag.AlignVCenter)

        right_col.addWidget(top_header)

        # Stacked pages container
        workspace = QWidget()
        ws_col = QVBoxLayout(workspace)
        ws_col.setContentsMargins(24, 18, 24, 14)
        ws_col.setSpacing(12)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_dashboard_page())
        self.pages.addWidget(self._build_analyze_page())
        self.pages.addWidget(self._build_queue_page())

        self.history_view = HistoryView(self.qm.db)
        self.pages.addWidget(self.history_view)

        self.playlists_view = PlaylistsView(
            self.qm.db, on_check_updates=lambda ids: self.qm.check_playlist_updates(playlist_ids=ids)
        )
        self.pages.addWidget(self.playlists_view)

        self.repair_view = RepairAndTrafficView(
            self.qm.db, self.qm.settings, resolve_download_dir(self.qm.settings)
        )
        self.pages.addWidget(self.repair_view)

        self.settings_view = SettingsView(self.qm.settings, show_save_button=True)
        self.settings_view.settings_saved.connect(self._on_settings_saved)
        self.pages.addWidget(self.settings_view)

        ws_col.addWidget(self.pages, stretch=1)

        # Collapsible Live Log Drawer
        self.log_drawer = QPlainTextEdit()
        self.log_drawer.setObjectName("logDrawer")
        self.log_drawer.setReadOnly(True)
        self.log_drawer.setMaximumBlockCount(400)
        self.log_drawer.setFixedHeight(92)
        self.log_drawer.setVisible(False)
        ws_col.addWidget(self.log_drawer)

        right_col.addWidget(workspace, stretch=1)
        shell.addWidget(right, stretch=1)

        self._nav_buttons[PAGE_DASHBOARD].setChecked(True)

    def switch_page(self, page_index: int) -> None:
        self.pages.setCurrentIndex(page_index)
        if page_index in self._nav_buttons:
            self._nav_buttons[page_index].setChecked(True)
        title, sub = _PAGE_META.get(page_index, ("Dashboard", ""))
        self.page_title_lbl.setText(title)
        self.page_sub_lbl.setText(sub)
        if page_index == PAGE_HISTORY:
            self.history_view.reload()
        elif page_index == PAGE_PLAYLISTS:
            self.playlists_view.reload()
        elif page_index == PAGE_REPAIR:
            self.repair_view.reload_traffic()
        elif page_index == PAGE_SETTINGS:
            self.settings_view.load_from_settings(self.qm.settings)

    def _connect_signals(self) -> None:
        self.qm.queue_changed.connect(self.refresh_queue)
        self.qm.item_stage.connect(self._on_item_stage)
        self.qm.status_changed.connect(self._on_status_changed)
        self.qm.recovery_changed.connect(self._on_recovery_changed)
        self.qm.log_emitted.connect(self._append_log)
        self.qm.extraction_busy.connect(self._on_extraction_busy)
        self.qm.playlist_analyzed.connect(self._on_playlist_analyzed)
        self.qm.analysis_failed.connect(self._on_analysis_failed)
        self.qm.notification.connect(self._on_notification)
        self.qm.history_changed.connect(self.history_view.reload)
        self.qm.playlists_changed.connect(self.playlists_view.reload)
        self.thumb_loader.thumbnail_ready.connect(self._on_thumbnail_ready)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+,"), self, activated=lambda: self.switch_page(PAGE_SETTINGS))
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._open_download_folder)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.url_edit.setFocus)

    def _sync_initial_status(self) -> None:
        stats = self.qm.db.get_queue_stats()
        if stats["remaining"] > 0:
            msg = f"Previous queue restored · {stats['completed']} completed, {stats['remaining']} remaining."
            self.header_status_pill.set_status("Paused")
            self.live_status_label.setText(msg)
            self.dash_status_lbl.setText(msg)
            self._sync_pause_button()

    def _format_protection_badge(self) -> str:
        s = self.qm.settings
        return f"1 request/time · {s.stream_buffer_mb} MB buffer · Delay: {s.delay_min_seconds}-{s.delay_max_seconds}s"

    def _format_sub_badge(self) -> str:
        s = self.qm.settings
        if not s.embed_subtitles:
            return "Subtitles: Off"
        return f"Subtitles: {s.subtitle_languages.upper()} embedded"
