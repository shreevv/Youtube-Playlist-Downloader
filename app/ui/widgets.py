"""Reusable Obsidian Precision widgets derived from Google Stitch DESIGN.md."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from app.models import ErrorCategory, ItemStatus, QueueItem, RecoveryState
from app.thumbnails import make_placeholder_thumbnail, rounded_pixmap
from app.traffic import format_duration, format_speed
from app.ui.icons import make_icon, make_icon_size, render_svg_pixmap

_BADGE_STYLES: dict[str, tuple[str, str, str]] = {
    "ready": ("#10B981", "rgba(16, 185, 129, 0.14)", "#065F46"),
    "completed": ("#10B981", "rgba(16, 185, 129, 0.14)", "#065F46"),
    "downloading": ("#F43F5E", "rgba(225, 29, 72, 0.14)", "#881337"),
    "merging": ("#38BDF8", "rgba(56, 189, 248, 0.14)", "#075985"),
    "fetching": ("#38BDF8", "rgba(56, 189, 248, 0.14)", "#075985"),
    "resuming": ("#38BDF8", "rgba(56, 189, 248, 0.14)", "#075985"),
    "waiting": ("#F59E0B", "rgba(245, 158, 11, 0.14)", "#78350F"),
    "retrying": ("#F59E0B", "rgba(245, 158, 11, 0.16)", "#92400E"),
    "paused": ("#94A3B8", "rgba(148, 163, 184, 0.14)", "#334155"),
    "auto recovery": ("#F59E0B", "rgba(245, 158, 11, 0.18)", "#B45309"),
    "action needed": ("#EF4444", "rgba(239, 68, 68, 0.16)", "#991B1B"),
    "failed": ("#EF4444", "rgba(239, 68, 68, 0.15)", "#991B1B"),
    "skipped": ("#94A3B8", "rgba(148, 163, 184, 0.12)", "#334155"),
    "finished": ("#38BDF8", "rgba(56, 189, 248, 0.14)", "#075985"),
}


class StatusPill(QLabel):
    """Compact semantic dot + text pill with 1px hairline border."""

    def __init__(self, text: str = "Ready", parent=None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(24)
        self.set_status(text)

    def set_status(self, text: str) -> None:
        fg, bg, bd = _BADGE_STYLES.get(text.lower(), ("#CBD5E1", "rgba(148, 163, 184, 0.14)", "#334155"))
        self.setText(f"●  {text}")
        self.setStyleSheet(
            f"""
            QLabel {{
                color: {fg};
                background-color: {bg};
                border: 1px solid {bd};
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 600;
            }}
            """
        )


class StatCard(QFrame):
    """Flat hairline KPI tile with tabular monospace value."""

    def __init__(self, label: str, value: str = "0", accent_color: str = "#F1F5F9", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("statCard")
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 10, 14, 10)
        col.setSpacing(2)
        self.label_w = QLabel(label.upper())
        self.label_w.setObjectName("sectionLabel")
        self.value_w = QLabel(value)
        self.value_w.setObjectName("statValue")
        self.value_w.setStyleSheet(
            f'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 20px; font-weight: 600; color: {accent_color};'
        )
        col.addWidget(self.label_w)
        col.addWidget(self.value_w)

    def set_value(self, value: str) -> None:
        self.value_w.setText(value)


class EmptyStateWidget(QFrame):
    """Clean empty-state panel with vector icon, headline, description & optional CTA."""

    action_clicked = Signal()

    def __init__(self, icon_name: str, title: str, description: str, cta_text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("emptyCard")
        col = QVBoxLayout(self)
        col.setContentsMargins(32, 36, 32, 36)
        col.setSpacing(10)
        col.setAlignment(Qt.AlignmentFlag.AlignCenter)

        icon_lbl = QLabel()
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(render_svg_pixmap(icon_name, color="#475569", size=34))
        col.addWidget(icon_lbl)

        self.title_lbl = QLabel(title)
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_lbl.setStyleSheet("font-size: 15px; font-weight: 600; color: #F1F5F9;")
        col.addWidget(self.title_lbl)

        self.desc_lbl = QLabel(description)
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc_lbl.setMaximumWidth(460)
        self.desc_lbl.setObjectName("mutedText")
        col.addWidget(self.desc_lbl, alignment=Qt.AlignmentFlag.AlignCenter)

        self.cta_btn = QPushButton(cta_text)
        self.cta_btn.setObjectName("primaryButton")
        self.cta_btn.setVisible(bool(cta_text))
        self.cta_btn.clicked.connect(self.action_clicked.emit)
        col.addWidget(self.cta_btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def set_text(self, title: str, description: str) -> None:
        self.title_lbl.setText(title)
        self.desc_lbl.setText(description)


class LoadingSkeletonRow(QFrame):
    """Lightweight flat placeholder row shown while playlist metadata is fetched."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("selectableRow")
        self.setFixedHeight(66)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(12)

        def _block(w: int, h: int, r: int = 4) -> QFrame:
            f = QFrame()
            f.setFixedSize(w, h)
            f.setStyleSheet(f"background-color: #1F2530; border-radius: {r}px; border: none;")
            return f

        row.addWidget(_block(16, 16, 4))
        row.addWidget(_block(38, 22, 4))
        row.addWidget(_block(82, 46, 6))
        col = QVBoxLayout()
        col.setSpacing(6)
        col.addWidget(_block(340, 13, 4))
        col.addWidget(_block(160, 10, 4))
        row.addLayout(col, stretch=1)
        row.addWidget(_block(52, 16, 4))


class CompletionBanner(QFrame):
    """Subtle emerald completion banner shown when every queued item succeeds."""

    open_folder_clicked = Signal()
    clear_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("completionBanner")
        self.setVisible(False)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(render_svg_pixmap("check_circle", color="#10B981", size=22))
        row.addWidget(icon_lbl)

        col = QVBoxLayout()
        col.setSpacing(1)
        self.title_lbl = QLabel("All downloads completed")
        self.title_lbl.setStyleSheet("font-size: 13px; font-weight: 600; color: #34D399;")
        self.desc_lbl = QLabel("")
        self.desc_lbl.setStyleSheet("font-size: 12px; color: #A7F3D0;")
        col.addWidget(self.title_lbl)
        col.addWidget(self.desc_lbl)
        row.addLayout(col, stretch=1)

        open_btn = QPushButton("Open folder")
        open_btn.setIcon(make_icon("folder", "#CBD5E1", 14))
        open_btn.setIconSize(make_icon_size(14))
        open_btn.clicked.connect(self.open_folder_clicked.emit)
        clear_btn = QPushButton("Clear completed")
        clear_btn.setObjectName("ghostButton")
        clear_btn.clicked.connect(self.clear_clicked.emit)
        row.addWidget(open_btn)
        row.addWidget(clear_btn)

    def update_counts(self, completed: int, skipped: int, visible: bool) -> None:
        if not visible or completed <= 0:
            self.setVisible(False)
            return
        self.title_lbl.setText(f"All {completed} video(s) completed")
        extra = f" · {skipped} unavailable skipped" if skipped > 0 else " · Files verified and archived"
        self.desc_lbl.setText(f"Subtitles embedded where available{extra}.")
        self.setVisible(True)


class RecoveryBanner(QFrame):
    """Smart Recovery card displayed when HTTP 429, bot check, FFmpeg, or low disk pauses the queue."""

    resume_clicked = Signal()
    settings_clicked = Signal()
    dismiss_pause_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("recoveryBanner")
        self.setVisible(False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)

        top = QHBoxLayout()
        self.icon_lbl = QLabel()
        self.icon_lbl.setPixmap(render_svg_pixmap("alert", color="#F59E0B", size=18))
        self.title_label = QLabel("Traffic restriction detected")
        self.title_label.setStyleSheet("font-size: 13px; font-weight: 600; color: #FCD34D;")
        self.counts_label = QLabel("")
        self.counts_label.setStyleSheet(
            'font-family: "Cascadia Mono", "Consolas", monospace; font-size: 11px; font-weight: 600; color: #FDE68A;'
        )
        top.addWidget(self.icon_lbl)
        top.addSpacing(4)
        top.addWidget(self.title_label)
        top.addStretch(1)
        top.addWidget(self.counts_label)
        layout.addLayout(top)

        self.message_label = QLabel("")
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet("font-size: 12px; color: #FEF3C7;")
        layout.addWidget(self.message_label)

        self.recommendation_label = QLabel("")
        self.recommendation_label.setWordWrap(True)
        self.recommendation_label.setStyleSheet("font-size: 11px; color: #CBD5E1;")
        layout.addWidget(self.recommendation_label)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.countdown_label = QLabel("")
        self.countdown_label.setStyleSheet(
            'font-size: 12px; font-weight: 600; color: #FBBF24; font-family: "Cascadia Mono", "Consolas", monospace;'
        )
        bottom.addWidget(self.countdown_label)
        bottom.addStretch(1)

        self.settings_btn = QPushButton("Open settings")
        self.settings_btn.clicked.connect(self.settings_clicked.emit)
        self.keep_paused_btn = QPushButton("Keep paused")
        self.keep_paused_btn.clicked.connect(self.dismiss_pause_clicked.emit)
        self.resume_btn = QPushButton("Resume now")
        self.resume_btn.setObjectName("amberButton")
        self.resume_btn.clicked.connect(self.resume_clicked.emit)

        bottom.addWidget(self.settings_btn)
        bottom.addWidget(self.keep_paused_btn)
        bottom.addWidget(self.resume_btn)
        layout.addLayout(bottom)

    def apply_state(self, state: RecoveryState) -> None:
        if not state.active:
            self.setVisible(False)
            return

        is_error = state.category in {
            ErrorCategory.BOT_CHECK.value,
            ErrorCategory.MISSING_FFMPEG.value,
            ErrorCategory.DISK_SPACE.value,
        }
        self.setProperty("severity", "error" if is_error else "warning")
        self.style().unpolish(self)
        self.style().polish(self)

        tone = "#F87171" if is_error else "#FCD34D"
        self.icon_lbl.setPixmap(render_svg_pixmap("alert", color="#EF4444" if is_error else "#F59E0B", size=18))
        self.title_label.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {tone};")
        self.title_label.setText(state.title or "Traffic restriction detected")
        self.counts_label.setText(
            f"{state.completed_count} / {state.total_count} completed · {state.remaining_count} remaining"
        )
        self.message_label.setText(f"{state.message} Queue and completed downloads are preserved.")
        self.recommendation_label.setText(state.recommendation)

        if state.auto_resume_enabled and state.remaining_seconds > 0:
            attempt_info = (
                f" · attempt {state.attempt}/{state.max_attempts}"
                if state.max_attempts > 0
                else ""
            )
            self.countdown_label.setText(
                f"WAITING – Auto-resume in {format_duration(state.remaining_seconds)}{attempt_info}"
            )
        elif state.auto_resume_enabled:
            self.countdown_label.setText("Resuming queue shortly...")
        else:
            self.countdown_label.setText("Paused — awaiting user action.")
        self.setVisible(True)


class SelectableVideoRow(QFrame):
    """Selectable video row for Playlist Analysis & Video Selection."""

    toggled = Signal(int, bool)

    def __init__(self, item: QueueItem, already_done: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.playlist_index = item.playlist_index
        self.thumbnail_url = item.thumbnail_url
        self.already_done = already_done
        self.title_lower = (item.title or "").lower()
        self.setObjectName("selectableRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(10)

        self.checkbox = QCheckBox()
        default_checked = (not already_done) and (item.status_enum is not ItemStatus.SKIPPED)
        self.checkbox.setChecked(default_checked)
        self.checkbox.setEnabled(item.status_enum is not ItemStatus.SKIPPED)
        self.checkbox.toggled.connect(lambda val: self.toggled.emit(self.playlist_index, val))
        row.addWidget(self.checkbox)

        idx_lbl = QLabel(f"{item.playlist_index:03d}")
        idx_lbl.setObjectName("indexBadge")
        idx_lbl.setFixedWidth(44)
        idx_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(idx_lbl)

        self.thumb_lbl = QLabel()
        self.thumb_lbl.setFixedSize(88, 50)
        self.thumb_lbl.setPixmap(make_placeholder_thumbnail(88, 50, radius=5))
        row.addWidget(self.thumb_lbl)

        col = QVBoxLayout()
        col.setSpacing(2)
        title_lbl = QLabel(item.title)
        title_lbl.setStyleSheet("font-size: 13px; font-weight: 500; color: #F1F5F9;")
        title_lbl.setToolTip(item.url)
        meta_parts = [p for p in (item.uploader, "Unavailable / Private" if item.status_enum is ItemStatus.SKIPPED else "") if p]
        meta_lbl = QLabel(" · ".join(meta_parts) or "YouTube video")
        meta_lbl.setObjectName("subtleText")
        col.addWidget(title_lbl)
        col.addWidget(meta_lbl)
        row.addLayout(col, stretch=1)

        if already_done:
            row.addWidget(StatusPill("Completed"))
        elif item.status_enum is ItemStatus.SKIPPED:
            row.addWidget(StatusPill("Skipped"))

        dur_lbl = QLabel(format_duration(item.duration_seconds) if item.duration_seconds else "--:--")
        dur_lbl.setObjectName("monoText")
        dur_lbl.setFixedWidth(56)
        dur_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(dur_lbl)

    def set_thumbnail(self, pixmap: QPixmap) -> None:
        if not pixmap.isNull():
            self.thumb_lbl.setPixmap(rounded_pixmap(pixmap, 88, 50, radius=5))


class QueueItemWidget(QFrame):
    """Compact Obsidian Precision queue row with thumbnail, tabular metrics & live merge stage."""

    retry_requested = Signal(int)
    open_requested = Signal(str)
    remove_requested = Signal(int)

    def __init__(self, item: QueueItem, parent=None) -> None:
        super().__init__(parent)
        self.item_id: int = int(item.id or -1)
        self.file_path: str = item.file_path
        self.thumbnail_url: str = item.thumbnail_url
        self.setObjectName("itemCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 9, 12, 9)
        outer.setSpacing(7)

        row = QHBoxLayout()
        row.setSpacing(10)

        self.index_label = QLabel(f"{item.playlist_index:03d}")
        self.index_label.setObjectName("indexBadge")
        self.index_label.setFixedWidth(44)
        self.index_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.index_label)

        self.thumb_lbl = QLabel()
        self.thumb_lbl.setFixedSize(64, 36)
        self.thumb_lbl.setPixmap(make_placeholder_thumbnail(64, 36, radius=4))
        row.addWidget(self.thumb_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.title_label = QLabel(item.title)
        self.title_label.setStyleSheet("font-size: 13px; font-weight: 500; color: #F1F5F9;")
        self.title_label.setToolTip(item.title)
        self.meta_label = QLabel("")
        self.meta_label.setObjectName("subtleText")
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.meta_label)
        row.addLayout(text_col, stretch=1)

        self.status_pill = StatusPill(item.status_enum.display)
        self.status_pill.setMinimumWidth(100)
        row.addWidget(self.status_pill)

        self.retry_btn = QPushButton("")
        self.retry_btn.setObjectName("iconButton")
        self.retry_btn.setIcon(make_icon("refresh", "#94A3B8", 14))
        self.retry_btn.setIconSize(make_icon_size(14))
        self.retry_btn.setFixedSize(28, 28)
        self.retry_btn.setStyleSheet("padding: 0px;")
        self.retry_btn.setToolTip("Retry this video")
        self.retry_btn.clicked.connect(lambda: self.retry_requested.emit(self.item_id))
        row.addWidget(self.retry_btn)

        self.open_btn = QPushButton("")
        self.open_btn.setObjectName("iconButton")
        self.open_btn.setIcon(make_icon("folder", "#94A3B8", 14))
        self.open_btn.setIconSize(make_icon_size(14))
        self.open_btn.setFixedSize(28, 28)
        self.open_btn.setStyleSheet("padding: 0px;")
        self.open_btn.setToolTip("Open file location")
        self.open_btn.clicked.connect(lambda: self.open_requested.emit(self.file_path))
        row.addWidget(self.open_btn)

        self.remove_btn = QPushButton("")
        self.remove_btn.setObjectName("iconButton")
        self.remove_btn.setIcon(make_icon("x", "#64748B", 14))
        self.remove_btn.setIconSize(make_icon_size(14))
        self.remove_btn.setFixedSize(28, 28)
        self.remove_btn.setStyleSheet("padding: 0px;")
        self.remove_btn.setToolTip("Remove from queue")
        self.remove_btn.clicked.connect(lambda: self.remove_requested.emit(self.item_id))
        row.addWidget(self.remove_btn)

        outer.addLayout(row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)
        outer.addWidget(self.progress_bar)

        self.update_item(item)

    def set_thumbnail(self, pixmap: QPixmap) -> None:
        if not pixmap.isNull():
            self.thumb_lbl.setPixmap(rounded_pixmap(pixmap, 64, 36, radius=4))

    def update_item(self, item: QueueItem) -> None:
        self.item_id = int(item.id or -1)
        self.file_path = item.file_path
        self.thumbnail_url = item.thumbnail_url
        self.index_label.setText(f"{item.playlist_index:03d}")
        self.title_label.setText(item.title)
        self.title_label.setToolTip(item.url)

        status = item.status_enum
        self.status_pill.set_status(status.display)

        pct = int(round(max(0.0, min(100.0, item.progress_percent))))
        self.progress_bar.setValue(100 if status is ItemStatus.COMPLETED else pct)
        self.progress_bar.setProperty("state", status.value)
        self.progress_bar.style().unpolish(self.progress_bar)
        self.progress_bar.style().polish(self.progress_bar)

        meta_parts: list[str] = [item.quality.upper()]
        if item.duration_seconds:
            meta_parts.append(format_duration(item.duration_seconds))
        if status is ItemStatus.DOWNLOADING:
            meta_parts.append(f"{pct}%")
            spd = format_speed(item.speed_bps)
            if spd:
                meta_parts.append(spd)
            if item.eta_seconds is not None:
                meta_parts.append(f"ETA {format_duration(item.eta_seconds)}")
        elif item.error_message:
            meta_parts.append(item.error_message.replace("\n", " ")[:120])
        elif status is ItemStatus.COMPLETED:
            meta_parts.append("Saved")

        self.meta_label.setText(" · ".join(meta_parts))
        self.meta_label.setToolTip(item.error_message or item.file_path or "")

        self.retry_btn.setVisible(status in {ItemStatus.FAILED, ItemStatus.SKIPPED})
        self.open_btn.setVisible(status is ItemStatus.COMPLETED and bool(item.file_path))

    def update_live_progress(
        self,
        percent: float,
        speed_bps: float,
        eta_seconds: Optional[int],
        stage: str = "",
    ) -> None:
        pct = int(round(max(0.0, min(100.0, percent))))
        self.progress_bar.setValue(pct)
        if stage and any(k in stage.lower() for k in ("merg", "verif", "embed", "convert", "prepar")):
            self.status_pill.set_status("Merging")
            self.progress_bar.setProperty("state", "merging")
            self.progress_bar.style().unpolish(self.progress_bar)
            self.progress_bar.style().polish(self.progress_bar)
            self.meta_label.setText(stage)
            return
        self.status_pill.set_status("Downloading")
        self.progress_bar.setProperty("state", "downloading")
        self.progress_bar.style().unpolish(self.progress_bar)
        self.progress_bar.style().polish(self.progress_bar)
        parts: list[str] = []
        if stage:
            parts.append(stage)
        parts.append(f"{pct}%")
        spd = format_speed(speed_bps)
        if spd:
            parts.append(spd)
        if eta_seconds is not None:
            parts.append(f"ETA {format_duration(eta_seconds)}")
        self.meta_label.setText(" · ".join(parts))
