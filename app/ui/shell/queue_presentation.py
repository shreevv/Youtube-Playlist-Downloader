"""Queue presentation, progress updates, log drawer, and widget list sync."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox, QVBoxLayout

from app.config import resolve_download_dir
from app.models import AppSettings, ItemStatus, QueueItem
from app.ui.icons import make_icon
from app.ui.widgets import EmptyStateWidget, QueueItemWidget

PAGE_DASHBOARD = 0
PAGE_QUEUE = 2


class QueuePresentationMixin:
    """Handles live queue status, progress updates, filtering, and window events."""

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
        eta_seconds: int | None,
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
