"""Tracked Playlists (Watch Mode) view — sequential update checks."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.db import Database
from app.ui.icons import make_icon, make_icon_size
from app.ui.views.common import _open_path


class PlaylistsView(QWidget):
    """Embedded Tracked Playlists manager."""

    def __init__(self, db: Database, on_check_updates: Callable[[list[int]], None], parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self._on_check_updates = on_check_updates
        self._playlists = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        intro = QLabel(
            "Enable Auto-Update on any tracked playlist to periodically check for new videos "
            "(sequentially, with polite delays between checks) and append only unfinished items."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedText")
        layout.addWidget(intro)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["AUTO", "PLAYLIST TITLE", "VIDEOS", "COMPLETED", "QUALITY", "LAST CHECKED"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, stretch=1)

        bottom = QHBoxLayout()
        check_sel = QPushButton("Check selected")
        check_sel.setIcon(make_icon("refresh", "#CBD5E1", 14))
        check_sel.setIconSize(make_icon_size(14))
        check_sel.clicked.connect(self._check_selected)
        check_all = QPushButton("Check all tracked")
        check_all.clicked.connect(self._check_all)
        open_btn = QPushButton("Open folder")
        open_btn.clicked.connect(self._open_selected)
        del_btn = QPushButton("Remove")
        del_btn.setObjectName("ghostButton")
        del_btn.clicked.connect(self._remove_selected)

        bottom.addWidget(check_sel)
        bottom.addWidget(check_all)
        bottom.addWidget(open_btn)
        bottom.addStretch(1)
        bottom.addWidget(del_btn)
        layout.addLayout(bottom)

        self.reload()

    def reload(self) -> None:
        self._playlists = self.db.list_playlists()
        self.table.setRowCount(len(self._playlists))
        for r, pl in enumerate(self._playlists):
            chk = QCheckBox()
            chk.setChecked(pl.auto_update)
            pid = pl.id
            chk.toggled.connect(lambda val, p_id=pid: self._toggle_auto(p_id, val))
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hl.addWidget(chk)
            self.table.setCellWidget(r, 0, holder)

            self.table.setItem(r, 1, QTableWidgetItem(pl.title))
            self.table.setItem(r, 2, QTableWidgetItem(str(pl.video_count)))
            self.table.setItem(r, 3, QTableWidgetItem(str(pl.completed_count)))
            self.table.setItem(r, 4, QTableWidgetItem(pl.quality.upper()))
            checked = pl.last_checked_at.replace("T", " ")[:19] if pl.last_checked_at else "Never"
            self.table.setItem(r, 5, QTableWidgetItem(checked))

    def _toggle_auto(self, playlist_id: int | None, enabled: bool) -> None:
        if playlist_id is not None:
            self.db.set_playlist_auto_update(playlist_id, enabled)

    def _check_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._playlists) and self._playlists[row].id is not None:
            self._on_check_updates([self._playlists[row].id])

    def _check_all(self) -> None:
        ids = [p.id for p in self._playlists if p.id is not None]
        if ids:
            self._on_check_updates(ids)

    def _open_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._playlists):
            _open_path(self._playlists[row].output_dir)

    def _remove_selected(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._playlists) and self._playlists[row].id is not None:
            self.db.delete_playlist(self._playlists[row].id)
            self.reload()
