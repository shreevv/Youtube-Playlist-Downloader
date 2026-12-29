"""Page layout builders for Dashboard, Playlist Analysis, and Download Queue."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.models import QualityPreset
from app.thumbnails import make_placeholder_thumbnail
from app.ui.icons import make_icon, make_icon_size, render_svg_pixmap
from app.ui.widgets import (
    CompletionBanner,
    EmptyStateWidget,
    LoadingSkeletonRow,
    RecoveryBanner,
    StatCard,
)

PAGE_DASHBOARD = 0
PAGE_ANALYZE = 1
PAGE_QUEUE = 2
PAGE_HISTORY = 3
PAGE_PLAYLISTS = 4
PAGE_REPAIR = 5
PAGE_SETTINGS = 6


class PagesBuilderMixin:
    """Constructs the primary Dashboard, Analyze, and Queue workspace pages."""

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
