# src/bpmmonster/ui/main_window.py
"""Main window: toolbar, track table, detail panel, status bar."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QHeaderView, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QSplitter,
                               QTableView, QToolBar)

from bpmmonster import library as lib
from bpmmonster import settings
from bpmmonster.lookup.getsongbpm import ATTRIBUTION, GetSongBPM
from bpmmonster.store.db import connect
from bpmmonster.ui.detail_panel import DetailPanel
from bpmmonster.ui.sidebar import Sidebar
from bpmmonster.store import lists as LS
from PySide6.QtWidgets import QMenu, QVBoxLayout, QWidget
from bpmmonster.ui.jobs import lookup_job, scan_job
from bpmmonster.ui import theme
from bpmmonster.ui.track_model import COLUMNS, ID_ROLE, PILL_TEXT_ROLE, PILLS_ROLE, SORT_ROLE, TrackTableModel
from bpmmonster.ui.worker import JobRunner


class MainWindow(QMainWindow):
    def __init__(self, db_path: str | Path):
        super().__init__()
        self.db_path = Path(db_path)
        self.conn = connect(self.db_path)
        self.runner: JobRunner | None = None
        self.setWindowTitle("BPM Monster")

        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.act_import = tb.addAction("Import folder…", self.import_folder)
        self.act_lookup = tb.addAction("Online lookup", self.online_lookup)
        tb.addSeparator()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search artist, title, genre")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(320)
        self.search.textChanged.connect(lambda _: self.refresh())
        tb.addWidget(self.search)
        self.checks_only = QCheckBox("Needs checking only")
        self.checks_only.toggled.connect(lambda _: self.refresh())
        tb.addWidget(self.checks_only)
        tb.addSeparator()
        tb.addAction("Settings…", self.open_settings)
        tb.addAction("About", self.about)

        self.model = TrackTableModel()
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setDragEnabled(True)
        self.table.setDragDropMode(QAbstractItemView.DragOnly)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.pill_delegate = theme.PillDelegate(PILLS_ROLE, PILL_TEXT_ROLE, self.table)
        for name in ("BPM", "Time", "Check"):
            self.table.setItemDelegateForColumn(COLUMNS.index(name), self.pill_delegate)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)

        self.detail = DetailPanel(self.conn)
        self.detail.changed.connect(self._track_changed)
        from PySide6.QtWidgets import QScrollArea
        detail_scroll = QScrollArea()
        detail_scroll.setWidget(self.detail)
        detail_scroll.setWidgetResizable(True)
        detail_scroll.setFrameShape(QScrollArea.NoFrame)
        detail_scroll.setMinimumWidth(340)
        detail_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        LS.backfill_sources(self.conn)
        self.view = lib.ALL
        self.sidebar = Sidebar(self.conn)
        self.sidebar.setMinimumWidth(240)
        self.sidebar.view_changed.connect(self._view_changed)
        self.sidebar.lists_changed.connect(lambda: self.refresh())
        self.view_title = QLabel("All tracks")
        self.view_title.setObjectName("viewTitle")
        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(8)
        cl.addWidget(self.view_title)
        cl.addWidget(self.table, 1)
        split = QSplitter(Qt.Horizontal)
        split.setObjectName("page")
        split.setContentsMargins(10, 0, 10, 0)
        split.addWidget(self.sidebar)
        split.addWidget(center)
        split.addWidget(detail_scroll)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 3)
        split.setStretchFactor(2, 1)
        split.setSizes([260, 760, 360])
        self.setCentralWidget(split)

        self.status_label = QLabel("")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.hide()
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.progress)
        self.refresh()
        widths = (32, 190, 250, 110, 60, 60, 60)
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

    # --- data -------------------------------------------------------------
    def refresh(self, keep_id: int | None = None) -> None:
        keep_id = keep_id if keep_id is not None else self.detail.track_id
        rows = lib.track_rows(self.conn, self.search.text(), self.checks_only.isChecked(), self.view)
        self.model.set_rows(rows)
        checks = sum(r.needs_check for r in rows)
        self.status_label.setText(f"{len(rows)} tracks · {checks} need checking")
        if keep_id is not None and self.model.row_of_id(keep_id) is not None:
            self.select_track(keep_id)

    def _view_changed(self, view) -> None:
        self.view = view
        self.view_title.setText(self._view_name(view))
        self.table.sortByColumn(-1, Qt.AscendingOrder)  # show a playlist in its own order
        self.refresh()

    def _view_name(self, view) -> str:
        if view.kind == "checks":
            return "Needs checking"
        if view.kind == "list":
            return next((l.name for l in LS.all_lists(self.conn) if l.id == view.id), "")
        if view.kind == "source":
            return next((s.name for s in LS.all_sources(self.conn) if s.id == view.id), "")
        return "All tracks"

    def selected_ids(self) -> list[int]:
        return [self.proxy.data(i, ID_ROLE) for i in self.table.selectionModel().selectedRows()]

    def _table_menu(self, pos) -> None:
        ids = self.selected_ids()
        if not ids:
            return
        menu = QMenu(self)
        add = menu.addMenu(f"Add {len(ids)} track{'s' if len(ids) > 1 else ''} to")
        for l in self.sidebar.user_lists():
            add.addAction(l.name, lambda lid=l.id: self.sidebar.add_tracks_to(lid, ids))
        if self.sidebar.user_lists():
            add.addSeparator()
        add.addAction("New playlist…", lambda: self._add_to_new("playlist", ids))
        add.addAction("New mix…", lambda: self._add_to_new("mix", ids))
        if self.view.kind == "list":
            menu.addAction("Remove from this list", lambda: self._remove_from_view(ids))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _add_to_new(self, kind: str, ids: list[int]) -> None:
        lid = self.sidebar.create(kind)
        if lid is not None:
            self.sidebar.add_tracks_to(lid, ids)

    def _remove_from_view(self, ids: list[int]) -> None:
        LS.remove_tracks(self.conn, self.view.id, ids)
        self.sidebar.reload()
        self.refresh()

    def select_track(self, track_id: int) -> None:
        src_row = self.model.row_of_id(track_id)
        if src_row is None:
            return
        idx = self.proxy.mapFromSource(self.model.index(src_row, 0))
        self.table.selectRow(idx.row())
        self.table.scrollTo(idx)
        self.detail.show_track(track_id)

    def _selection_changed(self, *_):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            self.detail.show_track(self.proxy.data(rows[0], ID_ROLE))

    def _track_changed(self, track_id: int) -> None:
        self.refresh(keep_id=track_id)

    # --- jobs -------------------------------------------------------------
    def _run(self, job, label: str) -> None:
        if self.runner and self.runner.is_running():
            QMessageBox.information(self, "BPM Monster", "Another job is still running.")
            return
        self.act_import.setEnabled(False)
        self.act_lookup.setEnabled(False)
        self.progress.show()
        self.status_label.setText(label)
        self.runner = JobRunner(self.db_path, job)
        self.runner.progress.connect(self.status_label.setText)
        self.runner.finished.connect(lambda msg: self._job_done(msg, ok=True))
        self.runner.failed.connect(lambda msg: self._job_done(msg, ok=False))
        self.runner.start()

    def _job_done(self, msg: str, ok: bool) -> None:
        self.progress.hide()
        self.sidebar.reload()
        self.act_import.setEnabled(True)
        self.act_lookup.setEnabled(True)
        self.refresh()
        if ok:
            self.statusBar().showMessage(msg, 15000)
        else:
            QMessageBox.warning(self, "BPM Monster", f"The job stopped: {msg}")

    def import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a music folder")
        if folder:
            self._run(scan_job(folder), f"Scanning {folder}…")

    def online_lookup(self) -> None:
        key = settings.getsongbpm_key()
        if not key:
            self.open_settings()
            key = settings.getsongbpm_key()
            if not key:
                return
        self._run(lookup_job(GetSongBPM(key)), "Looking up tracks online…")

    # --- dialogs ----------------------------------------------------------
    def open_settings(self) -> None:
        key, ok = QInputDialog.getText(
            self, "Settings", "GetSongBPM API key (free at getsongbpm.com/api):",
            QLineEdit.Password, settings.getsongbpm_key() or "")
        if ok and key.strip():
            settings.set_getsongbpm_key(key)
            self.statusBar().showMessage("API key saved", 5000)

    def about(self) -> None:
        QMessageBox.about(self, "About BPM Monster",
                          "BPM Monster: BPM, key and energy for your DJ library, "
                          f"with sources and confidence.\n\n{ATTRIBUTION}")

    def closeEvent(self, event) -> None:
        if self.runner and self.runner.is_running():
            self.runner.wait()
        self.conn.close()
        super().closeEvent(event)
