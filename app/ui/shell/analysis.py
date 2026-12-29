"""Playlist analysis, filtering, selection, enqueueing & thumbnail slots."""

from __future__ import annotations

from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from app.models import ExtractedPlaylist
from app.thumbnails import make_placeholder_thumbnail, rounded_pixmap
from app.traffic import format_duration
from app.ui.widgets import SelectableVideoRow

PAGE_ANALYZE = 1
PAGE_QUEUE = 2


class AnalysisMixin:
    """Event handlers driving the Dashboard URL bar and Playlist Analysis screen."""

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
