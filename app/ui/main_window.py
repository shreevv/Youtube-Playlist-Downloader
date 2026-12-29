"""Obsidian Precision PySide6 main window matching Google Stitch Option A (DESIGN.md)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import __version__
from app.config import get_app_dir, resolve_download_dir
from app.downloader import find_ffmpeg, find_js_runtime, has_ejs_solver
from app.models import (
    AppSettings,
    ExtractedPlaylist,
    ItemStatus,
    QualityPreset,
    QueueItem,
)
from app.queue_manager import QueueManager
from app.thumbnails import ThumbnailLoader, make_placeholder_thumbnail, rounded_pixmap
from app.traffic import format_duration
from app.ui.icons import make_icon, make_icon_size, render_svg_pixmap
from app.ui.views import (
    HistoryView,
    PlaylistsView,
    RepairAndTrafficView,
    SettingsView,
)
from app.ui.widgets import (
    CompletionBanner,
    EmptyStateWidget,
    LoadingSkeletonRow,
    QueueItemWidget,
    RecoveryBanner,
    SelectableVideoRow,
    StatCard,
    StatusPill,
)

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
    PAGE_PLAYLISTS: ("Tracked Playlists", "Manage playlists and polite sequential auto-updates"),
    PAGE_REPAIR: ("Repair & Recovery", "Merge leftover unmerged streams and inspect traffic events"),
    PAGE_SETTINGS: ("Settings", "Offline configuration for paths, subtitles, traffic protection & cookies"),
}


def _find_icon_path() -> Optional[Path]:
    for base in (get_app_dir(), Path(__file__).resolve().parent.parent.parent):
        candidate = base / "assets" / "app_icon.ico"
        if candidate.is_file():
            return candidate
    return None


class MainWindow(QMainWindow):
    """Commercial-grade dark desktop shell implementing Obsidian Precision (DESIGN.md)."""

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
        self._current_analysis: Optional[ExtractedPlaylist] = None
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

        # ---- Left Sidebar Rail (220px, DESIGN.md) ----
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

    # ---- Page 0: Dashboard ----------------------------------------------

    def _build_dashboard_page(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)

        # Command / URL input card
        input_card = QFrame()
        input_card.setObjectName("inputCard")
        il = QVBoxLayout(input_card)
        il.setContentsMargins(16, 14, 16, 14)
        il.setSpacing(10)

        lbl_row = QHBoxLayout()
        u_lbl = QLabel("VIDEO OR PLAYLIST URL")
        u_lbl.setObjectName("sectionLabel")
        q_lbl = QLabel("QUALITY")
        q_lbl.setObjectName("sectionLabel")
        q_lbl.setFixedWidth(142)
        lbl_row.addWidget(u_lbl, stretch=1)
        lbl_row.addWidget(q_lbl)
        lbl_row.addSpacing(212)
        il.addLayout(lbl_row)

        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Paste YouTube video or playlist URL...")
        self.url_edit.returnPressed.connect(self._on_analyze_clicked)
        ctrl.addWidget(self.url_edit, stretch=1)

        paste_btn = QPushButton("Paste")
        paste_btn.setIcon(make_icon("clipboard", "#CBD5E1", 14))
        paste_btn.setIconSize(make_icon_size(14))
        paste_btn.clicked.connect(self._paste_url)
        ctrl.addWidget(paste_btn)

        self.quality_combo = QComboBox()
        self.quality_combo.setFixedWidth(142)
        for preset in QualityPreset:
            self.quality_combo.addItem(preset.label, preset.value)
        qi = self.quality_combo.findData(self.qm.settings.quality)
        if qi >= 0:
            self.quality_combo.setCurrentIndex(qi)
        ctrl.addWidget(self.quality_combo)

        self.analyze_btn = QPushButton("Analyze")
        self.analyze_btn.setIcon(make_icon("analyze", "#F1F5F9", 14))
        self.analyze_btn.setIconSize(make_icon_size(14))
        self.analyze_btn.clicked.connect(self._on_analyze_clicked)
        ctrl.addWidget(self.analyze_btn)

        self.download_btn = QPushButton("Download")
        self.download_btn.setObjectName("primaryButton")
        self.download_btn.setIcon(make_icon("download", "#FFFFFF", 14))
        self.download_btn.setIconSize(make_icon_size(14))
        self.download_btn.clicked.connect(self._on_download_clicked)
        ctrl.addWidget(self.download_btn)
        il.addLayout(ctrl)

        opt_row = QHBoxLayout()
        self.single_only_check = QCheckBox("Single video only (ignore playlist parameter in watch URL)")
        self.single_only_check.setStyleSheet("font-size: 11px; color: #94A3B8;")
        opt_row.addWidget(self.single_only_check)
        opt_row.addStretch(1)
        self.protection_badge = QLabel(self._format_protection_badge())
        self.protection_badge.setObjectName("subtleText")
        opt_row.addWidget(self.protection_badge)
        il.addLayout(opt_row)
        col.addWidget(input_card)

        # Stats strip
        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self.stat_total = StatCard("Queued", "0", "#F1F5F9")
        self.stat_done = StatCard("Completed", "0", "#10B981")
        self.stat_rem = StatCard("Remaining", "0", "#38BDF8")
        self.stat_fail = StatCard("Failed", "0", "#EF4444")
        for sc in (self.stat_total, self.stat_done, self.stat_rem, self.stat_fail):
            stats_row.addWidget(sc)
        col.addLayout(stats_row)

        # Banners (shared logic synced with Queue)
        self.dash_recovery_banner = RecoveryBanner()
        self.dash_recovery_banner.resume_clicked.connect(self.qm.resume)
        self.dash_recovery_banner.settings_clicked.connect(lambda: self.switch_page(PAGE_SETTINGS))
        self.dash_recovery_banner.dismiss_pause_clicked.connect(self.qm.pause)
        col.addWidget(self.dash_recovery_banner)

        self.dash_completion_banner = CompletionBanner()
        self.dash_completion_banner.open_folder_clicked.connect(self._open_download_folder)
        self.dash_completion_banner.clear_clicked.connect(self.qm.clear_completed)
        col.addWidget(self.dash_completion_banner)

        # Queue snapshot card
        snap = QFrame()
        snap.setObjectName("queueCard")
        sl = QVBoxLayout(snap)
        sl.setContentsMargins(16, 14, 16, 12)
        sl.setSpacing(10)

        sh = QHBoxLayout()
        scol = QVBoxLayout()
        scol.setSpacing(1)
        st = QLabel("Active & recent queue")
        st.setObjectName("cardTitle")
        self.dash_summary_lbl = QLabel("0 videos · 0 completed · 0 remaining · Sequential mode")
        self.dash_summary_lbl.setObjectName("mutedText")
        scol.addWidget(st)
        scol.addWidget(self.dash_summary_lbl)
        sh.addLayout(scol)
        sh.addStretch(1)
        view_all_btn = QPushButton("Open full queue")
        view_all_btn.setObjectName("ghostButton")
        view_all_btn.clicked.connect(lambda: self.switch_page(PAGE_QUEUE))
        sh.addWidget(view_all_btn)
        sl.addLayout(sh)

        self.dash_status_lbl = QLabel("Ready — paste a URL above to analyze or download.")
        self.dash_status_lbl.setObjectName("subtleText")
        sl.addWidget(self.dash_status_lbl)

        self.dash_list_scroll = QScrollArea()
        self.dash_list_scroll.setWidgetResizable(True)
        self.dash_list_scroll.setMinimumHeight(90)
        self.dash_list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.dash_list_container = QWidget()
        self.dash_list_layout = QVBoxLayout(self.dash_list_container)
        self.dash_list_layout.setContentsMargins(0, 2, 4, 2)
        self.dash_list_layout.setSpacing(8)

        self.dash_empty = EmptyStateWidget(
            "download",
            "Ready for your next playlist",
            "Paste a YouTube video or playlist URL above to inspect titles, thumbnails, and durations before queueing — strictly 1 request at a time.",
            "Focus URL bar",
        )
        self.dash_empty.action_clicked.connect(self.url_edit.setFocus)
        self.dash_list_layout.addWidget(self.dash_empty)
        self.dash_list_layout.addStretch(1)
        self.dash_list_scroll.setWidget(self.dash_list_container)
        sl.addWidget(self.dash_list_scroll, stretch=1)

        # Quick action strip
        div = QFrame()
        div.setObjectName("divider")
        sl.addWidget(div)
        qa = QHBoxLayout()
        qa.setSpacing(8)
        self.dash_pause_btn = QPushButton("Pause")
        self.dash_pause_btn.setIcon(make_icon("pause", "#CBD5E1", 14))
        self.dash_pause_btn.setIconSize(make_icon_size(14))
        self.dash_pause_btn.clicked.connect(self._toggle_pause_resume)
        self.dash_retry_btn = QPushButton("Retry failed")
        self.dash_retry_btn.setIcon(make_icon("refresh", "#CBD5E1", 14))
        self.dash_retry_btn.setIconSize(make_icon_size(14))
        self.dash_retry_btn.clicked.connect(lambda: self.qm.retry_failed(include_skipped=False))
        repair_link = QPushButton("Repair unmerged")
        repair_link.setObjectName("ghostButton")
        repair_link.setIcon(make_icon("repair", "#94A3B8", 14))
        repair_link.setIconSize(make_icon_size(14))
        repair_link.clicked.connect(lambda: self.switch_page(PAGE_REPAIR))
        open_link = QPushButton("Open folder")
        open_link.setObjectName("ghostButton")
        open_link.setIcon(make_icon("folder", "#94A3B8", 14))
        open_link.setIconSize(make_icon_size(14))
        open_link.clicked.connect(self._open_download_folder)
        qa.addWidget(self.dash_pause_btn)
        qa.addWidget(self.dash_retry_btn)
        qa.addStretch(1)
        qa.addWidget(repair_link)
        qa.addWidget(open_link)
        sl.addLayout(qa)

        col.addWidget(snap, stretch=1)
        return page

    # ---- Page 1: Playlist Analysis & Video Selection --------------------

    def _build_analyze_page(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)

        # URL bar
        bar = QFrame()
        bar.setObjectName("inputCard")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(8)
        self.analyze_url_edit = QLineEdit()
        self.analyze_url_edit.setPlaceholderText("Paste YouTube playlist or video URL to inspect...")
        self.analyze_url_edit.returnPressed.connect(self._on_analyze_page_fetch)
        self.analyze_fetch_btn = QPushButton("Analyze")
        self.analyze_fetch_btn.setObjectName("primaryButton")
        self.analyze_fetch_btn.setIcon(make_icon("analyze", "#FFFFFF", 14))
        self.analyze_fetch_btn.setIconSize(make_icon_size(14))
        self.analyze_fetch_btn.clicked.connect(self._on_analyze_page_fetch)
        bl.addWidget(self.analyze_url_edit, stretch=1)
        bl.addWidget(self.analyze_fetch_btn)
        col.addWidget(bar)

        # Error card
        self.analyze_error_card = QFrame()
        self.analyze_error_card.setObjectName("errorCard")
        self.analyze_error_card.setVisible(False)
        el = QHBoxLayout(self.analyze_error_card)
        el.setContentsMargins(14, 12, 14, 12)
        el.setSpacing(12)
        e_icon = QLabel()
        e_icon.setPixmap(render_svg_pixmap("alert", "#EF4444", 20))
        self.analyze_error_lbl = QLabel("")
        self.analyze_error_lbl.setWordWrap(True)
        self.analyze_error_lbl.setStyleSheet("color: #FECACA; font-size: 12px;")
        e_retry = QPushButton("Retry")
        e_retry.clicked.connect(self._on_analyze_page_fetch)
        e_settings = QPushButton("Open settings")
        e_settings.clicked.connect(lambda: self.switch_page(PAGE_SETTINGS))
        el.addWidget(e_icon)
        el.addWidget(self.analyze_error_lbl, stretch=1)
        el.addWidget(e_retry)
        el.addWidget(e_settings)
        col.addWidget(self.analyze_error_card)

        # Playlist hero card
        self.hero_card = QFrame()
        self.hero_card.setObjectName("heroCard")
        self.hero_card.setVisible(False)
        hl = QHBoxLayout(self.hero_card)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(14)
        self.hero_thumb_lbl = QLabel()
        self.hero_thumb_lbl.setFixedSize(160, 90)
        self.hero_thumb_lbl.setPixmap(make_placeholder_thumbnail(160, 90, radius=6))
        hl.addWidget(self.hero_thumb_lbl)
        hcol = QVBoxLayout()
        hcol.setSpacing(4)
        self.hero_title_lbl = QLabel("Playlist Title")
        self.hero_title_lbl.setObjectName("heroTitle")
        self.hero_meta_lbl = QLabel("")
        self.hero_meta_lbl.setObjectName("mutedText")
        self.hero_sel_lbl = QLabel("")
        self.hero_sel_lbl.setObjectName("subtleText")
        hcol.addWidget(self.hero_title_lbl)
        hcol.addWidget(self.hero_meta_lbl)
        hcol.addWidget(self.hero_sel_lbl)
        hcol.addStretch(1)
        hl.addLayout(hcol, stretch=1)
        col.addWidget(self.hero_card)

        # Filter / selection toolbar
        self.sel_toolbar = QWidget()
        self.sel_toolbar.setVisible(False)
        stl = QHBoxLayout(self.sel_toolbar)
        stl.setContentsMargins(0, 0, 0, 0)
        stl.setSpacing(8)
        self.analyze_filter_edit = QLineEdit()
        self.analyze_filter_edit.setPlaceholderText("Filter videos by title...")
        self.analyze_filter_edit.textChanged.connect(self._filter_selectable_rows)
        sel_all_btn = QPushButton("Select all")
        sel_all_btn.clicked.connect(lambda: self._bulk_select(True))
        desel_btn = QPushButton("Deselect all")
        desel_btn.clicked.connect(lambda: self._bulk_select(False))
        skip_done_btn = QPushButton("Skip completed")
        skip_done_btn.clicked.connect(self._select_only_unfinished)
        stl.addWidget(self.analyze_filter_edit, stretch=1)
        stl.addWidget(sel_all_btn)
        stl.addWidget(desel_btn)
        stl.addWidget(skip_done_btn)
        col.addWidget(self.sel_toolbar)

        # Scrollable selection list / skeleton / empty state
        self.analyze_scroll = QScrollArea()
        self.analyze_scroll.setWidgetResizable(True)
        self.analyze_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.analyze_container = QWidget()
        self.analyze_layout = QVBoxLayout(self.analyze_container)
        self.analyze_layout.setContentsMargins(0, 2, 4, 2)
        self.analyze_layout.setSpacing(6)

        self.analyze_empty = EmptyStateWidget(
            "analyze",
            "Analyze a playlist before downloading",
            "Paste a YouTube playlist or video URL above to preview its cover, channel, total duration, and select exactly which videos to download.",
        )
        self.analyze_layout.addWidget(self.analyze_empty)

        self.skeleton_holder = QWidget()
        sk_col = QVBoxLayout(self.skeleton_holder)
        sk_col.setContentsMargins(0, 0, 0, 0)
        sk_col.setSpacing(6)
        for _ in range(5):
            sk_col.addWidget(LoadingSkeletonRow())
        self.skeleton_holder.setVisible(False)
        self.analyze_layout.addWidget(self.skeleton_holder)
        self.analyze_layout.addStretch(1)
        self.analyze_scroll.setWidget(self.analyze_container)
        col.addWidget(self.analyze_scroll, stretch=1)

        # Sticky footer action bar
        self.analyze_footer = QFrame()
        self.analyze_footer.setObjectName("stickyBar")
        self.analyze_footer.setVisible(False)
        afl = QHBoxLayout(self.analyze_footer)
        afl.setContentsMargins(14, 10, 14, 10)
        afl.setSpacing(10)
        self.analyze_footer_lbl = QLabel("0 selected")
        self.analyze_footer_lbl.setObjectName("mutedText")
        self.analyze_quality_combo = QComboBox()
        self.analyze_quality_combo.setFixedWidth(136)
        for preset in QualityPreset:
            self.analyze_quality_combo.addItem(preset.label, preset.value)
        self.queue_selected_btn = QPushButton("Queue selected")
        self.queue_selected_btn.setObjectName("primaryButton")
        self.queue_selected_btn.setIcon(make_icon("download", "#FFFFFF", 14))
        self.queue_selected_btn.setIconSize(make_icon_size(14))
        self.queue_selected_btn.clicked.connect(self._on_queue_selected)
        afl.addWidget(self.analyze_footer_lbl)
        afl.addStretch(1)
        afl.addWidget(QLabel("Quality:"))
        afl.addWidget(self.analyze_quality_combo)
        afl.addWidget(self.queue_selected_btn)
        col.addWidget(self.analyze_footer)
        return page

    # ---- Page 2: Full Queue & Active Downloads --------------------------

    def _build_queue_page(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(12)

        self.recovery_banner = RecoveryBanner()
        self.recovery_banner.resume_clicked.connect(self.qm.resume)
        self.recovery_banner.settings_clicked.connect(lambda: self.switch_page(PAGE_SETTINGS))
        self.recovery_banner.dismiss_pause_clicked.connect(self.qm.pause)
        col.addWidget(self.recovery_banner)

        self.completion_banner = CompletionBanner()
        self.completion_banner.open_folder_clicked.connect(self._open_download_folder)
        self.completion_banner.clear_clicked.connect(self.qm.clear_completed)
        col.addWidget(self.completion_banner)

        qcard = QFrame()
        qcard.setObjectName("queueCard")
        ql = QVBoxLayout(qcard)
        ql.setContentsMargins(16, 14, 16, 12)
        ql.setSpacing(10)

        qh = QHBoxLayout()
        qcol = QVBoxLayout()
        qcol.setSpacing(1)
        self.queue_summary_label = QLabel("0 videos · 0 completed · 0 remaining · Sequential mode")
        self.queue_summary_label.setObjectName("cardTitle")
        self.live_status_label = QLabel("Ready")
        self.live_status_label.setObjectName("mutedText")
        qcol.addWidget(self.queue_summary_label)
        qcol.addWidget(self.live_status_label)
        qh.addLayout(qcol)
        qh.addStretch(1)

        self._filter_group = QButtonGroup(self)
        self._filter_group.setExclusive(True)
        for label, key in (("All", "all"), ("Active", "active"), ("Completed", "completed"), ("Failed", "failed")):
            pill = QPushButton(label)
            pill.setObjectName("filterPill")
            pill.setCheckable(True)
            if key == "all":
                pill.setChecked(True)
            pill.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._filter_group.addButton(pill)
            qh.addWidget(pill)
        ql.addLayout(qh)

        self.overall_progress = QProgressBar()
        self.overall_progress.setRange(0, 100)
        self.overall_progress.setValue(0)
        self.overall_progress.setTextVisible(False)
        self.overall_progress.setFixedHeight(5)
        ql.addWidget(self.overall_progress)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setMinimumHeight(96)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 2, 4, 2)
        self.list_layout.setSpacing(7)

        self.empty_label = EmptyStateWidget(
            "queue",
            "Your download queue is empty",
            "Analyze a playlist or paste a video URL on the Dashboard to start sequential downloads.",
            "Go to Dashboard",
        )
        self.empty_label.action_clicked.connect(lambda: self.switch_page(PAGE_DASHBOARD))
        self.list_layout.addWidget(self.empty_label)
        self.list_layout.addStretch(1)
        self.scroll_area.setWidget(self.list_container)
        ql.addWidget(self.scroll_area, stretch=1)

        div = QFrame()
        div.setObjectName("divider")
        ql.addWidget(div)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.pause_resume_btn = QPushButton("Pause")
        self.pause_resume_btn.setIcon(make_icon("pause", "#CBD5E1", 14))
        self.pause_resume_btn.setIconSize(make_icon_size(14))
        self.pause_resume_btn.clicked.connect(self._toggle_pause_resume)
        self.retry_failed_btn = QPushButton("Retry failed")
        self.retry_failed_btn.setIcon(make_icon("refresh", "#CBD5E1", 14))
        self.retry_failed_btn.setIconSize(make_icon_size(14))
        self.retry_failed_btn.clicked.connect(lambda: self.qm.retry_failed(include_skipped=False))
        self.check_updates_btn = QPushButton("Check updates")
        self.check_updates_btn.clicked.connect(self._check_updates_clicked)

        self.repair_btn = QPushButton("Repair unmerged")
        self.repair_btn.setObjectName("ghostButton")
        self.repair_btn.clicked.connect(lambda: self.switch_page(PAGE_REPAIR))
        self.clear_completed_btn = QPushButton("Clear completed")
        self.clear_completed_btn.setObjectName("ghostButton")
        self.clear_completed_btn.clicked.connect(self.qm.clear_completed)
        self.open_folder_btn = QPushButton("Open folder")
        self.open_folder_btn.setObjectName("ghostButton")
        self.open_folder_btn.clicked.connect(self._open_download_folder)

        actions.addWidget(self.pause_resume_btn)
        actions.addWidget(self.retry_failed_btn)
        actions.addWidget(self.check_updates_btn)
        actions.addStretch(1)
        actions.addWidget(self.repair_btn)
        actions.addWidget(self.clear_completed_btn)
        actions.addWidget(self.open_folder_btn)
        ql.addLayout(actions)

        col.addWidget(qcard, stretch=1)
        return page

    # ---- Navigation & Signals -------------------------------------------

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

    # ---- Actions --------------------------------------------------------

    def _paste_url(self) -> None:
        text = QApplication.clipboard().text().strip()
        if text:
            self.url_edit.setText(text)
            self.url_edit.setFocus()

    def _on_analyze_clicked(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            self.switch_page(PAGE_ANALYZE)
            self.analyze_url_edit.setFocus()
            return
        self.analyze_url_edit.setText(url)
        self._trigger_analysis(url)

    def _on_analyze_page_fetch(self) -> None:
        url = self.analyze_url_edit.text().strip()
        if url:
            self._trigger_analysis(url)

    def _trigger_analysis(self, url: str) -> None:
        quality = str(self.quality_combo.currentData() or self.qm.settings.quality)
        single = self.single_only_check.isChecked()
        self.analyze_error_card.setVisible(False)
        self.hero_card.setVisible(False)
        self.sel_toolbar.setVisible(False)
        self.analyze_footer.setVisible(False)
        self.analyze_empty.setVisible(False)
        self._clear_selectable_rows()
        self.skeleton_holder.setVisible(True)
        self.switch_page(PAGE_ANALYZE)
        self.qm.analyze_url(url, quality=quality, single_video_only=single)

    def _on_download_clicked(self) -> None:
        url = self.url_edit.text().strip()
        quality = str(self.quality_combo.currentData() or self.qm.settings.quality)
        single = self.single_only_check.isChecked()
        self.qm.add_url(url, quality=quality, single_video_only=single)
        if url:
            self.url_edit.clear()

    def _clear_selectable_rows(self) -> None:
        for row in self._selectable_rows:
            self.analyze_layout.removeWidget(row)
            row.deleteLater()
        self._selectable_rows.clear()

    def _on_playlist_analyzed(self, extracted: ExtractedPlaylist) -> None:
        self._current_analysis = extracted
        self.skeleton_holder.setVisible(False)
        self.analyze_error_card.setVisible(False)
        self._clear_selectable_rows()

        self.hero_title_lbl.setText(extracted.title)
        dur = format_duration(extracted.total_duration_seconds) if extracted.total_duration_seconds else "unknown duration"
        kind = "Playlist" if extracted.is_playlist else "Single video"
        ch = extracted.uploader or "YouTube"
        self.hero_meta_lbl.setText(f"{kind} · {ch} · {len(extracted.entries)} video(s) · {dur} total")
        self.hero_thumb_lbl.setPixmap(make_placeholder_thumbnail(160, 90, radius=6))
        if extracted.thumbnail_url:
            pm = self.thumb_loader.request(extracted.thumbnail_url)
            if pm:
                self.hero_thumb_lbl.setPixmap(rounded_pixmap(pm, 160, 90, radius=6))
        self.hero_card.setVisible(True)

        aq = self.analyze_quality_combo.findData(self.quality_combo.currentData() or self.qm.settings.quality)
        if aq >= 0:
            self.analyze_quality_combo.setCurrentIndex(aq)

        done_ids = self.qm.db.get_completed_video_ids()
        for idx, item in enumerate(extracted.entries):
            row = SelectableVideoRow(item, already_done=(item.video_id in done_ids))
            row.toggled.connect(lambda _i, _v: self._update_selection_count())
            self._selectable_rows.append(row)
            self.analyze_layout.insertWidget(idx + 2, row)
            if item.thumbnail_url:
                pm = self.thumb_loader.request(item.thumbnail_url)
                if pm:
                    row.set_thumbnail(pm)

        self.sel_toolbar.setVisible(True)
        self.analyze_footer.setVisible(True)
        self.analyze_empty.setVisible(False)
        self._update_selection_count()

    def _on_analysis_failed(self, url: str, message: str) -> None:
        self.skeleton_holder.setVisible(False)
        self.analyze_error_lbl.setText(f"Could not analyze URL:\n{message}")
        self.analyze_error_card.setVisible(True)
        if not self._selectable_rows:
            self.analyze_empty.setVisible(True)

    def _filter_selectable_rows(self, query: str) -> None:
        q = (query or "").strip().lower()
        for row in self._selectable_rows:
            row.setVisible((not q) or (q in row.title_lower))

    def _bulk_select(self, checked: bool) -> None:
        for row in self._selectable_rows:
            if row.checkbox.isEnabled() and row.isVisible():
                row.checkbox.setChecked(checked)
        self._update_selection_count()

    def _select_only_unfinished(self) -> None:
        for row in self._selectable_rows:
            if row.checkbox.isEnabled():
                row.checkbox.setChecked(not row.already_done)
        self._update_selection_count()

    def _update_selection_count(self) -> None:
        selected = sum(1 for r in self._selectable_rows if r.checkbox.isChecked())
        total = len(self._selectable_rows)
        self.hero_sel_lbl.setText(f"{selected} of {total} video(s) selected")
        sub_note = "Subtitles embedded" if self.qm.settings.embed_subtitles else "Subtitles off"
        self.analyze_footer_lbl.setText(f"{selected} selected · {sub_note}")
        self.queue_selected_btn.setEnabled(selected > 0)

    def _on_queue_selected(self) -> None:
        if not self._current_analysis:
            return
        indices = [r.playlist_index for r in self._selectable_rows if r.checkbox.isChecked()]
        quality = str(self.analyze_quality_combo.currentData() or self.qm.settings.quality)
        added, _ = self.qm.enqueue_selected(
            self._current_analysis, selected_indices=indices, quality=quality, start_immediately=True
        )
        if added > 0:
            self.url_edit.clear()
            self.switch_page(PAGE_QUEUE)

    def _on_thumbnail_ready(self, url: str, pixmap: QPixmap) -> None:
        if self._current_analysis and self._current_analysis.thumbnail_url == url:
            self.hero_thumb_lbl.setPixmap(rounded_pixmap(pixmap, 160, 90, radius=6))
        for row in self._selectable_rows:
            if row.thumbnail_url == url:
                row.set_thumbnail(pixmap)
        for widget in self._item_widgets.values():
            if widget.thumbnail_url == url:
                widget.set_thumbnail(pixmap)
        for widget in self._dash_widgets.values():
            if widget.thumbnail_url == url:
                widget.set_thumbnail(pixmap)

    def _toggle_pause_resume(self) -> None:
        if self.qm.is_paused or self.qm.recovery_state.active:
            self.qm.resume()
        else:
            self.qm.pause()
        self._sync_pause_button()

    def _sync_pause_button(self) -> None:
        paused = self.qm.is_paused or self.qm.recovery_state.active
        label = "Resume" if paused else "Pause"
        icon_name = "play" if paused else "pause"
        for btn in (self.pause_resume_btn, self.dash_pause_btn):
            btn.setText(label)
            btn.setIcon(make_icon(icon_name, "#CBD5E1", 14))

    def _set_filter(self, key: str) -> None:
        self._filter_mode = key
        self.refresh_queue()

    def _on_extraction_busy(self, busy: bool, message: str) -> None:
        for btn in (self.analyze_btn, self.download_btn, self.analyze_fetch_btn):
            btn.setEnabled(not busy)
        self.analyze_btn.setText("Fetching..." if busy else "Analyze")
        self.download_btn.setText("Fetching..." if busy else "Download")
        if busy and message:
            self.live_status_label.setText(message)
            self.dash_status_lbl.setText(message)

    def _on_status_changed(self, badge: str, detail: str) -> None:
        self.header_status_pill.set_status(badge)
        self.live_status_label.setText(detail)
        self.dash_status_lbl.setText(detail)
        self._sync_pause_button()

    def _on_recovery_changed(self, state) -> None:
        self.recovery_banner.apply_state(state)
        self.dash_recovery_banner.apply_state(state)

    def _on_item_stage(
        self,
        item_id: int,
        percent: float,
        speed_bps: float,
        eta_seconds: Optional[int],
        stage: str,
    ) -> None:
        for pool in (self._item_widgets, self._dash_widgets):
            w = pool.get(item_id)
            if w is not None:
                w.update_live_progress(percent, speed_bps, eta_seconds, stage=stage)
        stats = self.qm.db.get_queue_stats()
        total = stats["total"]
        if total > 0:
            overall = ((stats["completed"] + stats["skipped"]) + (percent / 100.0)) / total * 100.0
            self.overall_progress.setValue(int(round(min(100.0, overall))))

    def _on_notification(self, level: str, message: str) -> None:
        if level == "error":
            QMessageBox.warning(self, "YouTube Playlist Downloader", message)
        else:
            self.live_status_label.setText(message)
            self.dash_status_lbl.setText(message)

    def _append_log(self, level: str, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_drawer.appendPlainText(f"[{ts}] [{level.upper()}] {message}")

    def _toggle_log_drawer(self, visible: bool) -> None:
        self.log_drawer.setVisible(visible)

    def _open_download_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(resolve_download_dir(self.qm.settings))))

    def _open_item_location(self, file_path: str) -> None:
        if not file_path:
            return
        p = Path(file_path)
        folder = p.parent if p.parent.exists() else resolve_download_dir(self.qm.settings)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _check_updates_clicked(self) -> None:
        playlists = self.qm.db.list_playlists()
        ids = [p.id for p in playlists if p.id is not None]
        if not ids:
            self._on_notification("info", "No tracked playlists yet. Analyze or download a playlist first.")
            return
        self.qm.check_playlist_updates(playlist_ids=ids)

    def _on_settings_saved(self, new_settings: AppSettings) -> None:
        self.qm.update_settings(new_settings)
        qi = self.quality_combo.findData(new_settings.quality)
        if qi >= 0:
            self.quality_combo.setCurrentIndex(qi)
        self.protection_badge.setText(self._format_protection_badge())
        self.sub_badge.setText(self._format_sub_badge())
        self.sidebar_buf_lbl.setText(f"{new_settings.stream_buffer_mb} MB buf · Smart Recovery")
        self.repair_view.set_settings(new_settings)

    # ---- Queue Rendering ------------------------------------------------

    def _matches_filter(self, item: QueueItem) -> bool:
        s = item.status_enum
        if self._filter_mode == "active":
            return s in {ItemStatus.DOWNLOADING, ItemStatus.WAITING, ItemStatus.RETRYING, ItemStatus.PAUSED}
        if self._filter_mode == "completed":
            return s is ItemStatus.COMPLETED
        if self._filter_mode == "failed":
            return s in {ItemStatus.FAILED, ItemStatus.SKIPPED}
        return True

    def _sync_widget_list(
        self,
        items: list[QueueItem],
        layout: QVBoxLayout,
        pool: dict[int, QueueItemWidget],
        empty_widget: EmptyStateWidget,
    ) -> None:
        empty_widget.setVisible(len(items) == 0)
        keep_ids: set[int] = set()
        for pos, item in enumerate(items):
            if item.id is None:
                continue
            keep_ids.add(item.id)
            widget = pool.get(item.id)
            if widget is None:
                widget = QueueItemWidget(item)
                widget.retry_requested.connect(self.qm.retry_single_item)
                widget.open_requested.connect(self._open_item_location)
                widget.remove_requested.connect(self.qm.remove_item)
                pool[item.id] = widget
                layout.insertWidget(pos + 1, widget)
            else:
                widget.update_item(item)
                if layout.indexOf(widget) != pos + 1:
                    layout.removeWidget(widget)
                    layout.insertWidget(pos + 1, widget)
            if item.thumbnail_url:
                pm = self.thumb_loader.request(item.thumbnail_url)
                if pm:
                    widget.set_thumbnail(pm)

        for item_id in list(pool.keys()):
            if item_id not in keep_ids:
                w = pool.pop(item_id)
                layout.removeWidget(w)
                w.deleteLater()

    def refresh_queue(self) -> None:
        items = self.qm.db.list_queue_items()
        stats = self.qm.db.get_queue_stats()

        self.stat_total.set_value(str(stats["total"]))
        self.stat_done.set_value(str(stats["completed"]))
        self.stat_rem.set_value(str(stats["remaining"]))
        self.stat_fail.set_value(str(stats["failed"]))

        q_btn = self._nav_buttons[PAGE_QUEUE]
        q_btn.setText(f"  Queue  ({stats['remaining']})" if stats["remaining"] > 0 else "  Queue")

        summary = (
            f"{stats['total']} video{'s' if stats['total'] != 1 else ''} · "
            f"{stats['completed']} completed · {stats['remaining']} remaining · Sequential mode"
        )
        if stats["failed"] > 0:
            summary += f" · {stats['failed']} failed"
        self.queue_summary_label.setText(summary)
        self.dash_summary_lbl.setText(summary)

        if stats["total"] > 0:
            done_pct = int(round((stats["completed"] + stats["skipped"]) / stats["total"] * 100.0))
            self.overall_progress.setValue(done_pct)
            state = "completed" if stats["remaining"] == 0 and stats["failed"] == 0 else "downloading"
            self.overall_progress.setProperty("state", state)
            self.overall_progress.style().unpolish(self.overall_progress)
            self.overall_progress.style().polish(self.overall_progress)
        else:
            self.overall_progress.setValue(0)

        all_done = stats["total"] > 0 and stats["remaining"] == 0 and stats["failed"] == 0 and stats["completed"] > 0
        self.completion_banner.update_counts(stats["completed"], stats["skipped"], all_done)
        self.dash_completion_banner.update_counts(stats["completed"], stats["skipped"], all_done)

        for btn in (self.retry_failed_btn, self.dash_retry_btn):
            btn.setEnabled(stats["failed"] > 0)
        self.clear_completed_btn.setEnabled(stats["completed"] > 0)
        self._sync_pause_button()

        visible_items = [it for it in items if self._matches_filter(it)]
        if items and not visible_items:
            self.empty_label.set_text(
                f"No {self._filter_mode} items",
                f"No videos currently match the '{self._filter_mode}' filter.",
            )
        elif not items:
            self.empty_label.set_text(
                "Your download queue is empty",
                "Analyze a playlist or paste a video URL on the Dashboard to start sequential downloads.",
            )
        self._sync_widget_list(visible_items, self.list_layout, self._item_widgets, self.empty_label)

        # Dashboard shows top active/upcoming/recent 4 items cleanly.
        active_first = sorted(
            items,
            key=lambda it: (
                0 if it.status_enum is ItemStatus.DOWNLOADING else (1 if it.status_enum in {ItemStatus.WAITING, ItemStatus.RETRYING, ItemStatus.PAUSED} else 2),
                it.playlist_index,
                it.id or 0,
            ),
        )[:4]
        self._sync_widget_list(active_first, self.dash_list_layout, self._dash_widgets, self.dash_empty)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.qm.set_ui_visible(True)
        self.refresh_queue()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.qm.set_ui_visible(False)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange:
            self.qm.set_ui_visible(not self.isMinimized() and self.isVisible())

    def closeEvent(self, event) -> None:  # noqa: N802
        self.thumb_loader.shutdown()
        self.repair_view.shutdown()
        self.qm.shutdown()
        super().closeEvent(event)
