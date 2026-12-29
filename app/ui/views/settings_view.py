"""Settings view — paths, quality, subtitles, traffic, cookies & power/startup."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from app.engine import find_ffmpeg, find_js_runtime, has_ejs_solver
from app.models import AppSettings, BrowserCookieSource, QualityPreset
from app.ui.icons import make_icon, make_icon_size


class SettingsView(QWidget):
    """Embedded Obsidian Precision Settings workspace."""

    settings_saved = Signal(object)

    def __init__(self, settings: AppSettings, show_save_button: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._settings = settings

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        tabs = QTabWidget()
        layout.addWidget(tabs, stretch=1)

        def _scroll_wrap(inner: QWidget) -> QScrollArea:
            sa = QScrollArea()
            sa.setWidgetResizable(True)
            sa.setWidget(inner)
            return sa

        # ---- General ----
        gen = QWidget()
        gen_form = QFormLayout(gen)
        gen_form.setContentsMargins(12, 12, 12, 12)
        gen_form.setSpacing(12)

        self.download_dir_edit = QLineEdit(settings.download_dir)
        browse_dl = QPushButton("Browse...")
        browse_dl.clicked.connect(self._browse_download_dir)
        dl_row = QHBoxLayout()
        dl_row.addWidget(self.download_dir_edit)
        dl_row.addWidget(browse_dl)
        gen_form.addRow("Download folder:", dl_row)

        self.archive_edit = QLineEdit(settings.archive_file)
        browse_arch = QPushButton("Browse...")
        browse_arch.clicked.connect(self._browse_archive)
        arch_row = QHBoxLayout()
        arch_row.addWidget(self.archive_edit)
        arch_row.addWidget(browse_arch)
        gen_form.addRow("Archive file:", arch_row)

        self.quality_combo = QComboBox()
        for preset in QualityPreset:
            self.quality_combo.addItem(preset.label, preset.value)
        idx = self.quality_combo.findData(settings.quality)
        if idx >= 0:
            self.quality_combo.setCurrentIndex(idx)
        gen_form.addRow("Default quality:", self.quality_combo)

        self.merge_combo = QComboBox()
        self.merge_combo.addItems(["mp4", "mkv", "webm"])
        self.merge_combo.setCurrentText(settings.merge_output_format or "mp4")
        gen_form.addRow("Video container:", self.merge_combo)

        self.mp3_bitrate_spin = QSpinBox()
        self.mp3_bitrate_spin.setRange(64, 320)
        self.mp3_bitrate_spin.setSingleStep(32)
        self.mp3_bitrate_spin.setValue(settings.mp3_bitrate_kbps)
        self.mp3_bitrate_spin.setSuffix(" kbps")
        gen_form.addRow("MP3 bitrate:", self.mp3_bitrate_spin)

        self.playlist_tpl_edit = QLineEdit(settings.output_template)
        gen_form.addRow("Playlist template:", self.playlist_tpl_edit)

        self.single_tpl_edit = QLineEdit(settings.single_output_template)
        gen_form.addRow("Single video template:", self.single_tpl_edit)

        self.subfolder_check = QCheckBox("Save each playlist in its own subfolder")
        self.subfolder_check.setChecked(settings.use_playlist_subfolder)
        gen_form.addRow("", self.subfolder_check)

        self.metadata_check = QCheckBox("Embed metadata tags (requires FFmpeg)")
        self.metadata_check.setChecked(settings.embed_metadata)
        gen_form.addRow("", self.metadata_check)

        self.thumbnail_check = QCheckBox("Embed cover thumbnail (requires FFmpeg)")
        self.thumbnail_check.setChecked(settings.embed_thumbnail)
        gen_form.addRow("", self.thumbnail_check)

        tabs.addTab(_scroll_wrap(gen), "General")

        # ---- Subtitles & Performance ----
        sub_tab = QWidget()
        sub_form = QFormLayout(sub_tab)
        sub_form.setContentsMargins(12, 12, 12, 12)
        sub_form.setSpacing(12)

        sub_note = QLabel(
            "Subtitles are embedded directly inside the video container in a single FFmpeg pass "
            "alongside video & audio. Downloads run strictly 1 HTTP request at a time with a fixed "
            "RAM buffer and offline JS challenge solver for maximum safe single-stream throughput."
        )
        sub_note.setWordWrap(True)
        sub_note.setObjectName("mutedText")
        sub_form.addRow(sub_note)

        self.embed_subs_check = QCheckBox("Embed subtitles directly inside the video file")
        self.embed_subs_check.setChecked(settings.embed_subtitles)
        sub_form.addRow("", self.embed_subs_check)

        self.sub_langs_edit = QLineEdit(settings.subtitle_languages)
        self.sub_langs_edit.setPlaceholderText("en  (or comma-separated like en,hi,es — or 'all')")
        sub_form.addRow("Subtitle languages:", self.sub_langs_edit)

        self.auto_subs_check = QCheckBox("Include auto-generated captions as fallback")
        self.auto_subs_check.setChecked(settings.include_auto_subtitles)
        sub_form.addRow("", self.auto_subs_check)

        self.keep_subs_check = QCheckBox("Keep sidecar .srt/.vtt files alongside video")
        self.keep_subs_check.setChecked(settings.keep_subtitle_files)
        sub_form.addRow("", self.keep_subs_check)

        self.chunk_mb_spin = QSpinBox()
        self.chunk_mb_spin.setRange(0, 100)
        self.chunk_mb_spin.setValue(settings.long_video_chunk_size_mb)
        self.chunk_mb_spin.setSuffix(" MB (0 = off)")
        sub_form.addRow("Single-stream chunk size:", self.chunk_mb_spin)

        self.stream_buffer_spin = QSpinBox()
        self.stream_buffer_spin.setRange(1, 128)
        self.stream_buffer_spin.setValue(settings.stream_buffer_mb)
        self.stream_buffer_spin.setSuffix(" MB")
        sub_form.addRow("Single-stream RAM buffer:", self.stream_buffer_spin)

        js_rt = find_js_runtime()
        ejs_ok = has_ejs_solver()
        js_lbl = QLabel(
            f"Offline JS challenge solver ready ({next(iter(js_rt)) if js_rt else 'no runtime'} + yt-dlp-ejs)"
            if (js_rt and ejs_ok)
            else "Missing JS runtime or yt-dlp-ejs (speeds may be throttled by YouTube)"
        )
        js_lbl.setWordWrap(True)
        js_lbl.setStyleSheet(
            "color: #10B981; font-size: 12px; font-weight: 500;" if (js_rt and ejs_ok) else "color: #F59E0B; font-size: 12px;"
        )
        sub_form.addRow("JS throttling solver:", js_lbl)

        self.auto_repair_check = QCheckBox("Auto-merge leftover .fXXX streams before re-downloading")
        self.auto_repair_check.setChecked(settings.auto_repair_unmerged)
        sub_form.addRow("", self.auto_repair_check)

        self.fallback_mkv_check = QCheckBox("Auto-fallback to MKV if MP4 mux fails")
        self.fallback_mkv_check.setChecked(settings.fallback_to_mkv_on_merge_error)
        sub_form.addRow("", self.fallback_mkv_check)

        self.faststart_spin = QSpinBox()
        self.faststart_spin.setRange(0, 5000)
        self.faststart_spin.setSingleStep(100)
        self.faststart_spin.setValue(settings.faststart_max_mb)
        self.faststart_spin.setSuffix(" MB")
        sub_form.addRow("MP4 faststart rewrite limit:", self.faststart_spin)

        self.merge_timeout_spin = QSpinBox()
        self.merge_timeout_spin.setRange(5, 240)
        self.merge_timeout_spin.setValue(settings.merge_timeout_minutes)
        self.merge_timeout_spin.setSuffix(" min")
        sub_form.addRow("Min FFmpeg merge timeout:", self.merge_timeout_spin)

        tabs.addTab(_scroll_wrap(sub_tab), "Subtitles && Performance")

        # ---- Traffic Protection ----
        tr = QWidget()
        tr_form = QFormLayout(tr)
        tr_form.setContentsMargins(12, 12, 12, 12)
        tr_form.setSpacing(12)

        hint = QLabel(
            "Strict sequential mode downloads one video and one HTTP stream at a time, "
            "adds polite delays between requests, auto-pauses on HTTP 429, and retries with exponential backoff."
        )
        hint.setWordWrap(True)
        hint.setObjectName("mutedText")
        tr_form.addRow(hint)

        self.delay_min_spin = QSpinBox()
        self.delay_min_spin.setRange(0, 600)
        self.delay_min_spin.setValue(settings.delay_min_seconds)
        self.delay_min_spin.setSuffix(" s")

        self.delay_max_spin = QSpinBox()
        self.delay_max_spin.setRange(0, 600)
        self.delay_max_spin.setValue(settings.delay_max_seconds)
        self.delay_max_spin.setSuffix(" s")
        delay_row = QHBoxLayout()
        delay_row.addWidget(QLabel("Min:"))
        delay_row.addWidget(self.delay_min_spin)
        delay_row.addSpacing(8)
        delay_row.addWidget(QLabel("Max:"))
        delay_row.addWidget(self.delay_max_spin)
        tr_form.addRow("Delay between videos:", delay_row)

        self.max_retries_spin = QSpinBox()
        self.max_retries_spin.setRange(0, 15)
        self.max_retries_spin.setValue(settings.max_retries)
        tr_form.addRow("Max retries per video:", self.max_retries_spin)

        self.base_retry_spin = QSpinBox()
        self.base_retry_spin.setRange(5, 600)
        self.base_retry_spin.setValue(settings.base_retry_delay_seconds)
        self.base_retry_spin.setSuffix(" s")
        tr_form.addRow("Base retry backoff:", self.base_retry_spin)

        self.auto_resume_429_check = QCheckBox("Automatically pause & resume on HTTP 429")
        self.auto_resume_429_check.setChecked(settings.auto_resume_on_429)
        tr_form.addRow("", self.auto_resume_429_check)

        self.pause_429_spin = QSpinBox()
        self.pause_429_spin.setRange(15, 3600)
        self.pause_429_spin.setValue(settings.rate_limit_pause_seconds)
        self.pause_429_spin.setSuffix(" s")
        tr_form.addRow("HTTP 429 cooldown:", self.pause_429_spin)

        self.max_429_resumes_spin = QSpinBox()
        self.max_429_resumes_spin.setRange(0, 20)
        self.max_429_resumes_spin.setValue(settings.rate_limit_max_auto_resumes)
        tr_form.addRow("Max 429 auto-resumes:", self.max_429_resumes_spin)

        self.adaptive_throttle_check = QCheckBox("Enable adaptive throttling detection & retry")
        self.adaptive_throttle_check.setChecked(settings.adaptive_throttling)
        tr_form.addRow("", self.adaptive_throttle_check)

        self.throttle_kbps_spin = QSpinBox()
        self.throttle_kbps_spin.setRange(16, 4096)
        self.throttle_kbps_spin.setValue(max(16, settings.throttle_speed_threshold_bps // 1024))
        self.throttle_kbps_spin.setSuffix(" KB/s")
        tr_form.addRow("Throttle speed threshold:", self.throttle_kbps_spin)

        self.throttle_dur_spin = QSpinBox()
        self.throttle_dur_spin.setRange(5, 300)
        self.throttle_dur_spin.setValue(settings.throttle_duration_seconds)
        self.throttle_dur_spin.setSuffix(" s")
        tr_form.addRow("Throttle trigger duration:", self.throttle_dur_spin)

        self.socket_timeout_spin = QSpinBox()
        self.socket_timeout_spin.setRange(10, 180)
        self.socket_timeout_spin.setValue(settings.socket_timeout_seconds)
        self.socket_timeout_spin.setSuffix(" s")
        tr_form.addRow("Socket timeout:", self.socket_timeout_spin)

        tabs.addTab(_scroll_wrap(tr), "Traffic Protection")

        # ---- Cookies & FFmpeg ----
        ck = QWidget()
        ck_form = QFormLayout(ck)
        ck_form.setContentsMargins(12, 12, 12, 12)
        ck_form.setSpacing(12)

        privacy_note = QLabel(
            "Browser cookies are passed directly to yt-dlp locally when needed (e.g. bot verification). "
            "This app NEVER requests or stores your YouTube password."
        )
        privacy_note.setWordWrap(True)
        privacy_note.setObjectName("mutedText")
        ck_form.addRow(privacy_note)

        self.cookie_combo = QComboBox()
        for src in BrowserCookieSource:
            self.cookie_combo.addItem(src.label, src.value)
        c_idx = self.cookie_combo.findData(settings.cookie_source)
        if c_idx >= 0:
            self.cookie_combo.setCurrentIndex(c_idx)
        self.cookie_combo.currentIndexChanged.connect(self._update_cookie_fields)
        ck_form.addRow("Cookie source:", self.cookie_combo)

        self.cookie_profile_edit = QLineEdit(settings.cookie_profile)
        self.cookie_profile_edit.setPlaceholderText("Optional (e.g. Default or Profile 1)")
        ck_form.addRow("Browser profile:", self.cookie_profile_edit)

        self.cookies_file_edit = QLineEdit(settings.cookies_file_path)
        self.cookies_file_edit.setPlaceholderText("Path to Netscape-format cookies.txt")
        browse_ck = QPushButton("Browse...")
        browse_ck.clicked.connect(self._browse_cookies_file)
        ck_row = QHBoxLayout()
        ck_row.addWidget(self.cookies_file_edit)
        ck_row.addWidget(browse_ck)
        ck_form.addRow("cookies.txt file:", ck_row)

        self.ffmpeg_edit = QLineEdit(settings.ffmpeg_path)
        self.ffmpeg_edit.setPlaceholderText("Leave empty to auto-detect PATH / bundled FFmpeg")
        browse_ff = QPushButton("Browse...")
        browse_ff.clicked.connect(self._browse_ffmpeg)
        ff_row = QHBoxLayout()
        ff_row.addWidget(self.ffmpeg_edit)
        ff_row.addWidget(browse_ff)
        ck_form.addRow("FFmpeg executable:", ff_row)

        self.ffmpeg_status_label = QLabel("")
        self.ffmpeg_status_label.setWordWrap(True)
        ck_form.addRow("Detected FFmpeg:", self.ffmpeg_status_label)
        self.ffmpeg_edit.textChanged.connect(self._refresh_ffmpeg_status)
        self._refresh_ffmpeg_status()
        self._update_cookie_fields()

        tabs.addTab(_scroll_wrap(ck), "Cookies && FFmpeg")

        # ---- Auto Updates ----
        au = QWidget()
        au_form = QFormLayout(au)
        au_form.setContentsMargins(12, 12, 12, 12)
        au_form.setSpacing(12)

        au_note = QLabel(
            "Playlists marked for Auto-Update inside the Playlists screen are checked sequentially "
            "with polite delays between checks. Only newly discovered unfinished videos are appended."
        )
        au_note.setWordWrap(True)
        au_note.setObjectName("mutedText")
        au_form.addRow(au_note)

        self.auto_update_check = QCheckBox("Enable automatic playlist update checks")
        self.auto_update_check.setChecked(settings.auto_update_playlists)
        au_form.addRow("", self.auto_update_check)

        self.auto_update_interval_spin = QSpinBox()
        self.auto_update_interval_spin.setRange(5, 1440)
        self.auto_update_interval_spin.setValue(settings.auto_update_interval_minutes)
        self.auto_update_interval_spin.setSuffix(" minutes")
        au_form.addRow("Check interval:", self.auto_update_interval_spin)

        power_note = QLabel(
            "Battery & Silent Restart Resume: When enabled, YouTube Playlist Downloader stays listed "
            "in Windows Task Manager \u2192 Startup apps so you can control it anytime. On restart, "
            "if unfinished, paused, or retryable failed downloads remain, it silently resumes them "
            "in the background (zero visible window, low CPU priority, zero idle polling) and exits "
            "immediately when done. If nothing is queued, it closes immediately and uses zero resources."
        )
        power_note.setWordWrap(True)
        power_note.setObjectName("mutedText")
        au_form.addRow(power_note)

        self.auto_resume_startup_check = QCheckBox(
            "Silently resume unfinished/errored downloads in background on Windows restart"
        )
        self.auto_resume_startup_check.setChecked(settings.auto_resume_on_startup)
        au_form.addRow("", self.auto_resume_startup_check)

        self.startup_delay_spin = QSpinBox()
        self.startup_delay_spin.setRange(0, 180)
        self.startup_delay_spin.setValue(settings.startup_delay_seconds)
        self.startup_delay_spin.setSuffix(" s")
        au_form.addRow("Network settle delay on boot:", self.startup_delay_spin)

        self.battery_saver_check = QCheckBox(
            "Battery saver mode (low process priority & reduced SQLite writes)"
        )
        self.battery_saver_check.setChecked(settings.battery_saver_mode)
        au_form.addRow("", self.battery_saver_check)

        self.progress_save_spin = QSpinBox()
        self.progress_save_spin.setRange(2, 60)
        self.progress_save_spin.setValue(settings.progress_save_interval_seconds)
        self.progress_save_spin.setSuffix(" s")
        au_form.addRow("Progress save interval:", self.progress_save_spin)

        tabs.addTab(_scroll_wrap(au), "Power && Updates")

        if show_save_button:
            footer = QHBoxLayout()
            self.saved_label = QLabel("")
            self.saved_label.setStyleSheet("color: #10B981; font-size: 12px;")
            save_btn = QPushButton("Save settings")
            save_btn.setObjectName("primaryButton")
            save_btn.setIcon(make_icon("check", "#FFFFFF", 15))
            save_btn.setIconSize(make_icon_size(15))
            save_btn.clicked.connect(self._emit_save)
            footer.addWidget(self.saved_label)
            footer.addStretch(1)
            footer.addWidget(save_btn)
            layout.addLayout(footer)
        else:
            self.saved_label = QLabel("")

    def load_from_settings(self, s: AppSettings) -> None:
        self._settings = s
        self.download_dir_edit.setText(s.download_dir)
        self.archive_edit.setText(s.archive_file)
        qi = self.quality_combo.findData(s.quality)
        if qi >= 0:
            self.quality_combo.setCurrentIndex(qi)
        self.merge_combo.setCurrentText(s.merge_output_format or "mp4")
        self.mp3_bitrate_spin.setValue(s.mp3_bitrate_kbps)
        self.playlist_tpl_edit.setText(s.output_template)
        self.single_tpl_edit.setText(s.single_output_template)
        self.subfolder_check.setChecked(s.use_playlist_subfolder)
        self.metadata_check.setChecked(s.embed_metadata)
        self.thumbnail_check.setChecked(s.embed_thumbnail)
        self.embed_subs_check.setChecked(s.embed_subtitles)
        self.sub_langs_edit.setText(s.subtitle_languages)
        self.auto_subs_check.setChecked(s.include_auto_subtitles)
        self.keep_subs_check.setChecked(s.keep_subtitle_files)
        self.chunk_mb_spin.setValue(s.long_video_chunk_size_mb)
        self.stream_buffer_spin.setValue(s.stream_buffer_mb)
        self.auto_repair_check.setChecked(s.auto_repair_unmerged)
        self.fallback_mkv_check.setChecked(s.fallback_to_mkv_on_merge_error)
        self.faststart_spin.setValue(s.faststart_max_mb)
        self.merge_timeout_spin.setValue(s.merge_timeout_minutes)
        self.delay_min_spin.setValue(s.delay_min_seconds)
        self.delay_max_spin.setValue(s.delay_max_seconds)
        self.max_retries_spin.setValue(s.max_retries)
        self.base_retry_spin.setValue(s.base_retry_delay_seconds)
        self.auto_resume_429_check.setChecked(s.auto_resume_on_429)
        self.pause_429_spin.setValue(s.rate_limit_pause_seconds)
        self.max_429_resumes_spin.setValue(s.rate_limit_max_auto_resumes)
        self.adaptive_throttle_check.setChecked(s.adaptive_throttling)
        self.throttle_kbps_spin.setValue(max(16, s.throttle_speed_threshold_bps // 1024))
        self.throttle_dur_spin.setValue(s.throttle_duration_seconds)
        self.socket_timeout_spin.setValue(s.socket_timeout_seconds)
        ci = self.cookie_combo.findData(s.cookie_source)
        if ci >= 0:
            self.cookie_combo.setCurrentIndex(ci)
        self.cookie_profile_edit.setText(s.cookie_profile)
        self.cookies_file_edit.setText(s.cookies_file_path)
        self.ffmpeg_edit.setText(s.ffmpeg_path)
        self.auto_update_check.setChecked(s.auto_update_playlists)
        self.auto_update_interval_spin.setValue(s.auto_update_interval_minutes)
        self.auto_resume_startup_check.setChecked(s.auto_resume_on_startup)
        self.startup_delay_spin.setValue(s.startup_delay_seconds)
        self.battery_saver_check.setChecked(s.battery_saver_mode)
        self.progress_save_spin.setValue(s.progress_save_interval_seconds)
        self._update_cookie_fields()
        self._refresh_ffmpeg_status()

    def _emit_save(self) -> None:
        updated = self.result_settings()
        self.settings_saved.emit(updated)
        self.saved_label.setText("Settings saved locally.")

    def _update_cookie_fields(self) -> None:
        source = self.cookie_combo.currentData()
        is_file = source == BrowserCookieSource.COOKIES_FILE.value
        is_browser = source not in {
            BrowserCookieSource.NONE.value,
            BrowserCookieSource.COOKIES_FILE.value,
        }
        self.cookies_file_edit.setEnabled(is_file)
        self.cookie_profile_edit.setEnabled(is_browser)

    def _refresh_ffmpeg_status(self) -> None:
        info = find_ffmpeg(self.ffmpeg_edit.text().strip())
        if info:
            self.ffmpeg_status_label.setText(f"{info.source}: {info.path}")
            self.ffmpeg_status_label.setStyleSheet("color: #10B981; font-size: 11px;")
        else:
            self.ffmpeg_status_label.setText("Not found — merging and MP3 extraction require FFmpeg.")
            self.ffmpeg_status_label.setStyleSheet("color: #EF4444; font-size: 11px;")

    def _browse_download_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Download Folder", self.download_dir_edit.text())
        if folder:
            self.download_dir_edit.setText(folder)

    def _browse_archive(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Select Archive File", self.archive_edit.text(), "Text Files (*.txt);;All Files (*)"
        )
        if path:
            self.archive_edit.setText(path)

    def _browse_cookies_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select cookies.txt", self.cookies_file_edit.text(), "Text Files (*.txt);;All Files (*)"
        )
        if path:
            self.cookies_file_edit.setText(path)

    def _browse_ffmpeg(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Locate ffmpeg.exe", self.ffmpeg_edit.text(), "Executable (ffmpeg.exe);;All Files (*)"
        )
        if path:
            self.ffmpeg_edit.setText(path)

    def result_settings(self) -> AppSettings:
        return AppSettings(
            download_dir=self.download_dir_edit.text().strip(),
            archive_file=self.archive_edit.text().strip(),
            quality=str(self.quality_combo.currentData() or QualityPreset.Q_1080P.value),
            output_template=self.playlist_tpl_edit.text().strip() or "%(playlist_index)03d - %(title)s.%(ext)s",
            single_output_template=self.single_tpl_edit.text().strip() or "%(title)s.%(ext)s",
            merge_output_format=self.merge_combo.currentText(),
            mp3_bitrate_kbps=self.mp3_bitrate_spin.value(),
            embed_metadata=self.metadata_check.isChecked(),
            embed_thumbnail=self.thumbnail_check.isChecked(),
            embed_subtitles=self.embed_subs_check.isChecked(),
            subtitle_languages=self.sub_langs_edit.text().strip() or "en",
            include_auto_subtitles=self.auto_subs_check.isChecked(),
            keep_subtitle_files=self.keep_subs_check.isChecked(),
            long_video_chunk_size_mb=self.chunk_mb_spin.value(),
            stream_buffer_mb=self.stream_buffer_spin.value(),
            auto_repair_unmerged=self.auto_repair_check.isChecked(),
            fallback_to_mkv_on_merge_error=self.fallback_mkv_check.isChecked(),
            faststart_max_mb=self.faststart_spin.value(),
            merge_timeout_minutes=self.merge_timeout_spin.value(),
            strict_sequential=True,
            delay_min_seconds=self.delay_min_spin.value(),
            delay_max_seconds=max(self.delay_min_spin.value(), self.delay_max_spin.value()),
            max_retries=self.max_retries_spin.value(),
            base_retry_delay_seconds=self.base_retry_spin.value(),
            rate_limit_pause_seconds=self.pause_429_spin.value(),
            rate_limit_max_auto_resumes=self.max_429_resumes_spin.value(),
            auto_resume_on_429=self.auto_resume_429_check.isChecked(),
            adaptive_throttling=self.adaptive_throttle_check.isChecked(),
            throttle_speed_threshold_bps=self.throttle_kbps_spin.value() * 1024,
            throttle_duration_seconds=self.throttle_dur_spin.value(),
            socket_timeout_seconds=self.socket_timeout_spin.value(),
            use_playlist_subfolder=self.subfolder_check.isChecked(),
            cookie_source=str(self.cookie_combo.currentData() or BrowserCookieSource.NONE.value),
            cookie_profile=self.cookie_profile_edit.text().strip(),
            cookies_file_path=self.cookies_file_edit.text().strip(),
            ffmpeg_path=self.ffmpeg_edit.text().strip(),
            auto_update_playlists=self.auto_update_check.isChecked(),
            auto_update_interval_minutes=self.auto_update_interval_spin.value(),
            auto_resume_on_startup=self.auto_resume_startup_check.isChecked(),
            startup_delay_seconds=self.startup_delay_spin.value(),
            battery_saver_mode=self.battery_saver_check.isChecked(),
            progress_save_interval_seconds=self.progress_save_spin.value(),
        ).normalized()
