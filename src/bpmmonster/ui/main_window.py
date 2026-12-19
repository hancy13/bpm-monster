# src/bpmmonster/ui/main_window.py
"""Main window: toolbar, track table, detail panel, status bar."""
from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QHeaderView, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QSplitter,
                               QTableView, QToolBar)

from bpmmonster import library as lib
from bpmmonster import settings
from bpmmonster.lookup.getsongbpm import ATTRIBUTION, GetSongBPM
from bpmmonster.store.db import connect
from bpmmonster.ui.detail_panel import DetailPanel, NextTracksCard
from bpmmonster.ui.sidebar import DropZone, ViewHeader
from bpmmonster.ui.sidebar import Sidebar
from bpmmonster.store import lists as LS
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QStackedWidget, QToolButton, QVBoxLayout, QWidget
from bpmmonster.ui.jobs import (analyze_job, apple_job, lookup_job, mix_job, scan_job, spotify_job,
                               spotify_playlists_job)
from bpmmonster.ui.curve_chart import MixCard
from bpmmonster.ui.sidebar import TRACKS_MIME
from bpmmonster.store import mixes as M
from bpmmonster.ordering.curve import targets
from bpmmonster.ui import theme
from bpmmonster.ui.track_model import COLUMNS, ID_ROLE, PILL_TEXT_ROLE, PILLS_ROLE, SORT_ROLE, TrackTableModel
from bpmmonster.ui.worker import JobRunner


class TrackTable(QTableView):
    """Track table that reorders a list when its own rows are dropped onto it."""
    reorder = Signal(list, int)   # track ids, target source row

    def __init__(self):
        super().__init__()
        self.reorder_enabled = False

    def _accepts(self, e) -> bool:
        return self.reorder_enabled and e.source() is self and e.mimeData().hasFormat(TRACKS_MIME)

    def dragEnterEvent(self, e):
        if self._accepts(e):
            e.setDropAction(Qt.MoveAction)
            e.accept()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if self._accepts(e):
            e.setDropAction(Qt.MoveAction)
            e.accept()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if not self._accepts(e):
            e.ignore()
            return
        ids = json.loads(bytes(e.mimeData().data(TRACKS_MIME)).decode())
        idx = self.indexAt(e.position().toPoint())
        model = self.model()
        if idx.isValid():
            row = model.mapToSource(idx).row()
            if self.dropIndicatorPosition() == QAbstractItemView.BelowItem:
                row += 1
        else:
            row = model.sourceModel().rowCount()
        e.setDropAction(Qt.IgnoreAction)   # we move the rows ourselves; stop Qt removing anything
        e.accept()
        self.reorder.emit(ids, row)


class MainWindow(QMainWindow):
    def __init__(self, db_path: str | Path):
        super().__init__()
        self.db_path = Path(db_path)
        self.conn = connect(self.db_path)
        self.runner: JobRunner | None = None
        self._job_active = False
        self._old_runners: list[JobRunner] = []
        self._mix_notes: dict[int, str] = {}
        self.setWindowTitle("BPM Monster")

        # toolbar row (inside the page, like the mockup)
        self.act_import = self._tool("🗀  Import folder", self.import_folder)
        self.act_spotify = self._tool("◉  Spotify", self.import_spotify)
        self.act_apple = self._tool("♫  Apple Music XML", self.import_apple)
        self.act_analyze = self._tool("∿  Analyze", self.analyze)
        self.act_lookup = self._tool("⌕  Online lookup", self.online_lookup)
        self.act_build = self._tool("⇄  Build mix order", self.build_mix_order)
        more = QToolButton()
        more.setText("⋯")
        more.setObjectName("more")
        more.setPopupMode(QToolButton.InstantPopup)
        more_menu = QMenu(more)
        more_menu.addAction("Settings…", self.open_settings)
        more_menu.addAction("About BPM Monster", self.about)
        more.setMenu(more_menu)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        for b in (self.act_import, self.act_spotify, self.act_apple, self.act_analyze, self.act_lookup):
            tools.addWidget(b)
        tools.addStretch(1)
        tools.addWidget(self.act_build)
        tools.addWidget(more)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, artist, genre, tags")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _: self.refresh())
        self.checks_only = QPushButton("⚠  0 need checking")
        self.checks_only.setObjectName("checkPill")
        self.checks_only.setCheckable(True)
        self.checks_only.setToolTip("Show only tracks that need your ear")
        self.checks_only.toggled.connect(lambda _: self.refresh())
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        search_row = QHBoxLayout()
        search_row.setSpacing(10)
        search_row.addWidget(self.search, 1)
        search_row.addWidget(self.checks_only)
        search_row.addWidget(self.count_label)

        self.model = TrackTableModel()
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.table = TrackTable()
        self.table.reorder.connect(self._reorder)
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setDragEnabled(True)
        self.table.setDragDropMode(QAbstractItemView.DragOnly)
        self.table.setDropIndicatorShown(True)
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
        self._apply_delegates()
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)

        self.detail = DetailPanel(self.conn)
        self.detail.changed.connect(self._track_changed)
        self.next_card = NextTracksCard(self.conn)
        self.next_card.picked.connect(self._jump_to)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        cards.addWidget(self.detail, 1)
        self.mix_card = MixCard()
        self.mix_card.regenerate.connect(self.regenerate_mix)
        self.mix_card.export.connect(self.export_mix)
        self.card_stack = QStackedWidget()
        self.card_stack.addWidget(self.next_card)
        self.card_stack.addWidget(self.mix_card)
        cards.addWidget(self.card_stack, 1)
        cards_w = QWidget()
        cards_w.setLayout(cards)
        cards.setContentsMargins(0, 0, 0, 0)

        LS.backfill_sources(self.conn)
        self.view = lib.ALL
        self.sidebar = Sidebar(self.conn)
        self.sidebar.setMinimumWidth(250)
        self.sidebar.setMaximumWidth(380)
        self.sidebar.view_changed.connect(self._view_changed)
        self.sidebar.lists_changed.connect(lambda: self.refresh())
        self.sidebar.resync_source.connect(self.resync_source)

        self.header = ViewHeader()
        self.view_title = self.header.name
        self.drop_zone = DropZone()
        self.drop_zone.dropped.connect(self._dropped_on_view)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(self.drop_zone)

        vsplit = QSplitter(Qt.Vertical)
        vsplit.addWidget(self.stack)
        vsplit.addWidget(cards_w)
        vsplit.setStretchFactor(0, 3)
        vsplit.setStretchFactor(1, 2)
        vsplit.setSizes([430, 300])

        center = QWidget()
        center.setObjectName("panel")
        center.setAttribute(Qt.WA_StyledBackground, True)
        cl = QVBoxLayout(center)
        cl.setContentsMargins(14, 14, 14, 14)
        cl.setSpacing(10)
        cl.addLayout(tools)
        from bpmmonster.ui.update_banner import UpdateBanner
        self.update_banner = UpdateBanner()
        cl.addWidget(self.update_banner)
        cl.addWidget(self.header)
        cl.addLayout(search_row)
        cl.addWidget(vsplit, 1)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.sidebar)
        split.addWidget(center)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 1100])
        page = QWidget()
        page.setObjectName("page")
        pl = QVBoxLayout(page)
        pl.setContentsMargins(12, 12, 12, 4)
        pl.addWidget(split)
        self.setCentralWidget(page)

        self.status_label = QLabel("")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.hide()
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.progress)
        self.refresh()
        self._set_widths()

    def _set_widths(self) -> None:
        widths = (34, 260, 190, 90, 60, 80, 64, 56, 120)
        if self.model.columns()[0] == "#":
            widths = (36,) + widths
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

    def _apply_delegates(self) -> None:
        cols = self.model.columns()
        for i in range(len(cols)):
            self.table.setItemDelegateForColumn(i, None)
        for name in ("BPM", "Time", "Check"):
            self.table.setItemDelegateForColumn(cols.index(name), self.pill_delegate)

    def _current_mix(self) -> int | None:
        if self.view.kind != "list":
            return None
        kind = next((l.kind for l in LS.all_lists(self.conn) if l.id == self.view.id), None)
        return self.view.id if kind == "mix" else None

    # --- data -------------------------------------------------------------
    def refresh(self, keep_id: int | None = None) -> None:
        keep_id = keep_id if keep_id is not None else self.detail.track_id
        rows = lib.track_rows(self.conn, self.search.text(), self.checks_only.isChecked(), self.view)
        mix = self._current_mix()
        was_mix = self.model.columns()[0] == "#"
        self.model.set_rows(rows)
        self.model.set_mix_info(self._mix_info(mix) if mix is not None else None)
        if was_mix != (mix is not None):
            self._apply_delegates()
            self._set_widths()
        self.card_stack.setCurrentWidget(self.mix_card if mix is not None else self.next_card)
        self.act_build.setEnabled(mix is not None)
        self.act_build.setToolTip("Order this mix along a BPM curve" if mix is not None
                                  else "Select or create a mix first")
        if mix is not None:
            self._update_mix_card(mix)
        checks = sum(r.needs_check for r in lib.track_rows(self.conn, "", False, self.view))
        self.checks_only.setText(f"⚠  {checks} need checking")
        self.checks_only.setVisible(checks > 0 or self.checks_only.isChecked())
        self.count_label.setText(f"{len(rows)} tracks")
        self.count_label.setToolTip("")
        if self._source_kind() in ("spotify", "apple"):
            no_bpm = sum(1 for r in rows if not r.bpm)
            if no_bpm:
                self.count_label.setText(f"{len(rows)} tracks · {no_bpm} without BPM")
                self.count_label.setToolTip("Add the audio file (Import folder) or type the BPM in the detail "
                                            "panel to give these tracks a BPM.")
        self.header.show_view(self._view_kind_label(self.view), self._view_name(self.view), len(rows))
        empty_list = self.view.kind == "list" and not rows and not self.search.text()
        self.stack.setCurrentWidget(self.drop_zone if empty_list else self.table)
        if keep_id is not None and self.model.row_of_id(keep_id) is not None:
            self.select_track(keep_id)

    def _mix_info(self, mix: int) -> dict:
        order = LS.list_track_ids(self.conn, mix)
        locked = set(M.locks(self.conn, mix).values())
        trans = {t.to_id: t for t in lib.mix_transitions(self.conn, mix)}
        return {tid: (i, tid in locked, trans.get(tid)) for i, tid in enumerate(order, start=1)}

    def _update_mix_card(self, mix: int) -> None:
        s = M.get_settings(self.conn, mix)
        bpms = [float(r.bpm) for r in lib.track_rows(self.conn, "", False, lib.View("list", mix)) if r.bpm]
        self.mix_card.chart.set_data(targets(s.start_bpm, s.end_bpm, len(bpms), s.shape) if len(bpms) > 1 else [],
                                     bpms)
        self.mix_card.notes.setText(self._mix_notes.get(mix, ""))

    def _reorder(self, ids: list[int], row: int) -> None:
        if self.view.kind != "list":
            return
        LS.move_tracks(self.conn, self.view.id, ids, row)
        self.refresh(keep_id=ids[0] if ids else None)

    def _view_kind_label(self, view) -> str:
        if view.kind == "list":
            kind = next((l.kind for l in LS.all_lists(self.conn) if l.id == view.id), "playlist")
            return {"playlist": "Playlist", "mix": "Mix", "folder": "Folder"}[kind]
        if view.kind == "source":
            return {"spotify": "Spotify playlist", "apple": "Apple Music playlist"}.get(
                self._source_kind() or "", "Imported folder")
        return "Library"

    def _dropped_on_view(self, ids: list[int]) -> None:
        if self.view.kind == "list":
            self.sidebar.add_tracks_to(self.view.id, ids)

    def _jump_to(self, track_id: int) -> None:
        if self.model.row_of_id(track_id) is None:
            self.search.setText("")
            self.checks_only.setChecked(False)
            if self.model.row_of_id(track_id) is None:
                self.sidebar.select(lib.ALL)
        self.select_track(track_id)

    def _source_kind(self) -> str | None:
        if self.view.kind != "source":
            return None
        return next((s.kind for s in LS.all_sources(self.conn) if s.id == self.view.id), None)

    def _tool(self, text: str, slot) -> QPushButton:
        b = QPushButton(text)
        b.clicked.connect(slot)
        return b

    def _view_changed(self, view) -> None:
        self.view = view
        self.table.sortByColumn(-1, Qt.AscendingOrder)  # show a playlist in its own order
        is_list = view.kind == "list"
        self.table.setSortingEnabled(not is_list)
        self.table.reorder_enabled = is_list
        self.table.setDragDropMode(QAbstractItemView.DragDrop if is_list else QAbstractItemView.DragOnly)
        self.table.setDefaultDropAction(Qt.MoveAction if is_list else Qt.CopyAction)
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
        mix = self._current_mix()
        if mix is not None:
            locked = set(M.locks(self.conn, mix).values())
            menu.addSeparator()
            if any(t not in locked for t in ids):
                menu.addAction("Lock position", lambda: self._set_locks(mix, ids, True))
            if any(t in locked for t in ids):
                menu.addAction("Unlock", lambda: self._set_locks(mix, ids, False))
        if self.view.kind == "list":
            menu.addAction("Remove from this list", lambda: self._remove_from_view(ids))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _set_locks(self, mix: int, ids: list[int], locked: bool) -> None:
        for t in ids:
            M.set_lock(self.conn, mix, t, locked)
        self.refresh()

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
        self.next_card.show_track(track_id)

    def _selection_changed(self, *_):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            tid = self.proxy.data(rows[0], ID_ROLE)
            self.detail.show_track(tid)
            self.next_card.show_track(tid)

    def _track_changed(self, track_id: int) -> None:
        self.refresh(keep_id=track_id)

    # --- jobs -------------------------------------------------------------
    def _run(self, job, label: str, on_done=None, live: bool = False) -> None:
        if self._busy():
            return
        self._job_active = True
        # a finished job's thread may still be winding down: keep it alive until it has
        if self.runner is not None and self.runner.is_running():
            self._old_runners.append(self.runner)
        self._old_runners = [r for r in self._old_runners if r.is_running()]
        for b in self._job_buttons():
            b.setEnabled(False)
        self.progress.show()
        self.status_label.setText(label)
        self.runner = JobRunner(self.db_path, job)
        self.runner.progress.connect(self.status_label.setText)
        if live:  # show each result in the table as soon as it's saved
            self.runner.progress.connect(lambda _msg: self.refresh())
        done = on_done or (lambda msg, ok: self._job_done(msg, ok))
        def finish(msg: str, ok: bool) -> None:
            self._job_active = False  # cleared before `done`, so it can start the next step
            done(msg, ok)
        self.runner.finished.connect(lambda msg: finish(msg, True))
        self.runner.failed.connect(lambda msg: finish(msg, False))
        self.runner.start()

    def _job_done(self, msg: str, ok: bool) -> None:
        self.progress.hide()
        self.sidebar.reload()
        for b in self._job_buttons():
            b.setEnabled(True)
        self.refresh()
        if ok:
            self.statusBar().showMessage(msg, 15000)
        else:
            QMessageBox.warning(self, "BPM Monster", f"The job stopped: {msg}")

    def _job_buttons(self):
        return (self.act_import, self.act_lookup, self.act_analyze, self.act_spotify, self.act_apple)

    def _busy(self) -> bool:
        if self._job_active:
            QMessageBox.information(self, "BPM Monster", "Another job is still running.")
            return True
        return False

    # --- streaming imports ---------------------------------------------------
    def import_apple(self) -> None:
        from bpmmonster.importers.apple import parse_library
        from bpmmonster.ui.import_dialogs import PlaylistPicker
        if self._busy():
            return
        xml, _ = QFileDialog.getOpenFileName(self, "Choose your Apple Music / iTunes library XML",
                                             str(Path.home()), "Library XML (*.xml)")
        if not xml:
            return
        try:
            library = parse_library(xml)
        except Exception as exc:  # noqa: BLE001 - not a library file
            QMessageBox.warning(self, "BPM Monster", f"Could not read that file: {exc}")
            return
        done = {s.location.rsplit("#", 1)[-1] for s in LS.all_sources(self.conn) if s.kind == "apple"}
        items = []
        for p in library.playlists:
            n = len(p.track_ids)
            label = f"{p.name} · {n} track{'s' if n != 1 else ''}" + (" · imported" if p.persistent_id in done else "")
            items.append((p.persistent_id, label, p.persistent_id in done))
        picker = PlaylistPicker(items, "Choose Apple Music playlists", self)
        if picker.exec() and picker.selected_ids():
            self._run(apple_job(xml, picker.selected_ids()), "Step 1: importing Apple Music playlists…",
                      on_done=lambda msg, ok: self._after_import(msg, ok, analyse=True))

    def import_spotify(self) -> None:
        from bpmmonster.ui.import_dialogs import SpotifyConnectDialog
        if self._busy():
            return
        if not settings.spotify_client_id() or not settings.spotify_tokens():
            if not SpotifyConnectDialog(self.db_path, self).exec():
                return
        found: list = []
        self._run(spotify_playlists_job(found), "Fetching your Spotify playlists…",
                  on_done=lambda msg, ok: self._spotify_fetched(found, msg, ok))

    def _spotify_fetched(self, found: list, msg: str, ok: bool) -> None:
        from bpmmonster.ui.import_dialogs import PlaylistPicker
        if not ok:
            self._job_done(msg, ok)
            return
        self.progress.hide()
        for b in self._job_buttons():
            b.setEnabled(True)
        self.status_label.setText("")
        done = {s.location.removeprefix("playlist:") for s in LS.all_sources(self.conn) if s.kind == "spotify"}
        items = [(p.id, f"{p.name} · {p.owner} · {p.total} tracks" + (" · imported" if p.id in done else ""),
                  p.id in done) for p in found]
        picker = PlaylistPicker(items, "Choose Spotify playlists", self)
        if picker.exec() and picker.selected_ids():
            self._run(spotify_job(picker.selected_ids(), {p.id: p for p in found}),
                      "Step 1: importing Spotify playlists…",
                      on_done=lambda msg, ok: self._after_import(msg, ok, analyse=False))

    def resync_source(self, source_id: int) -> None:
        src = next((s for s in LS.all_sources(self.conn) if s.id == source_id), None)
        if src is None or self._busy():
            return
        if src.kind == "spotify":
            self._run(spotify_job([src.location.removeprefix("playlist:")], skip_unchanged=True),
                      f"Re-syncing {src.name}…",
                      on_done=lambda msg, ok: self._after_import(msg, ok, analyse=False))
        elif src.kind == "apple":
            xml, _, pid = src.location.rpartition("#")
            if not Path(xml).exists():
                QMessageBox.warning(self, "BPM Monster", f"The library XML is gone: {xml}")
                return
            self._run(apple_job(xml, [pid]), f"Re-importing {src.name}…",
                      on_done=lambda msg, ok: self._after_import(msg, ok, analyse=True))

    def _after_import(self, msg: str, ok: bool, analyse: bool) -> None:
        """Imports run in separate steps: import (playlist shows up), then analyse new files,
        then look up BPMs online one track at a time with the table updating live."""
        self._job_done(msg, ok)
        if not ok:
            return
        if analyse:
            self._run(analyze_job(), "Step 2: analysing new audio files…",
                      on_done=lambda m, k: self._after_analyse(m, k), live=True)
        else:
            self._after_analyse("", True)

    def _after_analyse(self, msg: str, ok: bool) -> None:
        if msg:
            self._job_done(msg, ok)
        if not ok:
            return
        key = settings.getsongbpm_key()
        if key:
            self._run(lookup_job(GetSongBPM(key)), "Looking up BPMs online, one track at a time…", live=True)

    def import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a music folder")
        if folder:
            self._run(scan_job(folder), f"Scanning {folder}…")

    def analyze(self) -> None:
        self._run(analyze_job(), "Analysing tracks that are new or changed…")

    def online_lookup(self) -> None:
        key = settings.getsongbpm_key()
        if not key:
            self.open_settings()
            key = settings.getsongbpm_key()
            if not key:
                return
        self._run(lookup_job(GetSongBPM(key)), "Looking up BPMs online, one track at a time…", live=True)

    # --- mixes ------------------------------------------------------------
    def build_mix_order(self) -> None:
        mix = self._current_mix()
        if mix is None:
            QMessageBox.information(self, "BPM Monster", "Select or create a mix first.")
            return
        from bpmmonster.ui.mix_dialog import MixDialog
        dlg = MixDialog(self.conn, mix, M.get_settings(self.conn, mix), len(LS.list_track_ids(self.conn, mix)), self)
        if dlg.exec():
            self.run_mix_build(mix, dlg.settings(), dlg.budget())

    def run_mix_build(self, list_id: int, s, budget_s: float = 2.0, wait: bool = False, seed: int = 0) -> None:
        job = mix_job(list_id, s, budget_s, seed)
        done = lambda msg, ok: self._mix_done(list_id, msg, ok)
        if wait:
            try:
                done(job(self.conn, lambda _m: None), True)
            except Exception as e:  # noqa: BLE001 - shown to the user like a job failure
                done(str(e), False)
            return
        self._run(job, "Building mix order…", on_done=done)

    def _mix_done(self, list_id: int, msg: str, ok: bool) -> None:
        if ok:
            notes = msg.split(" · ")[1:]
            self._mix_notes[list_id] = " · ".join(notes)
        self._job_done(msg, ok)

    def regenerate_mix(self) -> None:
        mix = self._current_mix()
        if mix is not None:
            self.run_mix_build(mix, M.get_settings(self.conn, mix), seed=int(time.time()))

    def export_mix(self, fmt: str) -> None:
        from bpmmonster import export as X
        mix = self._current_mix()
        if mix is None:
            return
        name = self._view_name(self.view) or "mix"
        default = str(Path.home() / "Documents" / f"{name}.{fmt}")
        filters = {"txt": "Text (*.txt)", "csv": "CSV (*.csv)", "m3u": "M3U playlist (*.m3u)"}
        path, _ = QFileDialog.getSaveFileName(self, "Export mix", default, filters[fmt])
        if not path:
            return
        rows = lib.set_rows(self.conn, mix)
        if fmt == "csv":
            X.set_list_csv(path, rows)
        else:
            text = X.set_list_txt(name, rows) if fmt == "txt" else X.m3u(rows)
            Path(path).write_text(text, encoding="utf-8")
        self.statusBar().showMessage(f"Exported {len(rows)} tracks to {path}", 10000)

    # --- dialogs ----------------------------------------------------------
    def open_settings(self) -> None:
        from bpmmonster.ui.settings_dialog import SettingsDialog
        if SettingsDialog(self).exec():
            self.statusBar().showMessage("Settings saved", 5000)
            if self.detail.track_id is not None:
                self.next_card.show_track(self.detail.track_id)

    def about(self) -> None:
        from bpmmonster import __version__
        QMessageBox.about(self, "About BPM Monster",
                          f"BPM Monster {__version__}\n\nBPM, key and energy for your DJ library, "
                          f"with sources and confidence.\n\n{ATTRIBUTION}")

    def closeEvent(self, event) -> None:
        if self.runner and self.runner.is_running():
            self.runner.wait()
        self.conn.close()
        super().closeEvent(event)
