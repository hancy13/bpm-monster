"""Library sidebar: All tracks, Needs checking, your playlists/mixes/folders, imported sources."""
from __future__ import annotations

import json
import sqlite3

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPushButton, QToolButton, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from bpmmonster import library as lib
from bpmmonster.store import lists as LS

TRACKS_MIME = "application/x-bpmmonster-tracks"
LIST_MIME = "application/x-bpmmonster-list"
VIEW_ROLE = Qt.UserRole + 1
ICONS = {"playlist": "♫", "mix": "◎", "folder": "▸", "source": "⌂", "all": "≡", "checks": "!"}
KIND_NAMES = {"playlist": "Playlist", "mix": "Mix", "folder": "Folder"}


def tracks_mime(track_ids: list[int]) -> QMimeData:
    m = QMimeData()
    m.setData(TRACKS_MIME, json.dumps(track_ids).encode())
    return m


class _Tree(QTreeWidget):
    """Tree that accepts dropped tracks on playlists/mixes and dragged lists on folders."""

    def __init__(self, sidebar: "Sidebar"):
        super().__init__()
        self.sidebar = sidebar
        self.setHeaderHidden(True)
        self.setIndentation(14)
        self.setRootIsDecorated(False)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setObjectName("sidebarTree")

    def mimeData(self, items):
        view = items[0].data(0, VIEW_ROLE) if items else None
        if not view or view.kind != "list":
            return None
        m = QMimeData()
        m.setData(LIST_MIME, str(view.id).encode())
        return m

    def mimeTypes(self):
        return [TRACKS_MIME, LIST_MIME]

    def _target(self, event):
        item = self.itemAt(event.position().toPoint())
        return item.data(0, VIEW_ROLE) if item else None

    def _accepts(self, event) -> bool:
        view = self._target(event)
        md = event.mimeData()
        if md.hasFormat(TRACKS_MIME):
            return bool(view) and view.kind == "list" and self.sidebar.kind_of(view.id) != "folder"
        if md.hasFormat(LIST_MIME):
            return view is None or (view.kind == "list" and self.sidebar.kind_of(view.id) == "folder")
        return False

    def dragEnterEvent(self, event):
        event.acceptProposedAction() if (event.mimeData().hasFormat(TRACKS_MIME)
                                         or event.mimeData().hasFormat(LIST_MIME)) else event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction() if self._accepts(event) else event.ignore()

    def dropEvent(self, event):
        if not self._accepts(event):
            event.ignore()
            return
        view = self._target(event)
        md = event.mimeData()
        if md.hasFormat(TRACKS_MIME):
            self.sidebar.add_tracks_to(view.id, json.loads(bytes(md.data(TRACKS_MIME)).decode()))
        else:
            self.sidebar.move_into(int(bytes(md.data(LIST_MIME)).decode()), view.id if view else None)
        event.acceptProposedAction()


class Sidebar(QWidget):
    view_changed = Signal(object)   # lib.View
    lists_changed = Signal()        # playlists or their contents changed

    def __init__(self, conn: sqlite3.Connection):
        super().__init__()
        self.conn = conn
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._kinds: dict[int, str] = {}
        self.current: lib.View = lib.ALL

        title = QLabel("Your library")
        title.setObjectName("title")
        self.create_btn = QToolButton()
        self.create_btn.setText("+ Create")
        self.create_btn.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.create_btn)
        for kind in ("playlist", "mix", "folder"):
            menu.addAction(f"{ICONS[kind]}  New {KIND_NAMES[kind].lower()}",
                           lambda k=kind: self.create(k))
        self.create_btn.setMenu(menu)
        head = QHBoxLayout()
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.create_btn)

        self.chips: dict[str, QPushButton] = {}
        chips = QHBoxLayout()
        chips.setSpacing(6)
        for key, text in (("playlist", "Playlists"), ("mix", "Mixes"), ("source", "Imported")):
            b = QPushButton(text)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.toggled.connect(lambda checked, k=key: self._chip_toggled(k, checked))
            self.chips[key] = b
            chips.addWidget(b)
        chips.addStretch(1)

        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Search in your library")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda _: self.reload())

        self.tree = _Tree(self)
        self.tree.itemSelectionChanged.connect(self._selected)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._context_menu)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        layout.addLayout(head)
        layout.addLayout(chips)
        layout.addWidget(self.filter)
        layout.addWidget(self.tree, 1)
        self.reload()

    # --- building the tree -----------------------------------------------
    def _chip_toggled(self, key: str, checked: bool) -> None:
        if checked:  # chips are exclusive, like Spotify's
            for k, b in self.chips.items():
                if k != key and b.isChecked():
                    b.blockSignals(True)
                    b.setChecked(False)
                    b.blockSignals(False)
        self.reload()

    def _active_chip(self) -> str | None:
        return next((k for k, b in self.chips.items() if b.isChecked()), None)

    def _item(self, text: str, view: lib.View, sub: str = "") -> QTreeWidgetItem:
        it = QTreeWidgetItem([text if not sub else f"{text}\n{sub}"])
        it.setData(0, VIEW_ROLE, view)
        it.setToolTip(0, text)
        return it

    def reload(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        chip = self._active_chip()
        needle = self.filter.text().strip().lower()
        lists = LS.all_lists(self.conn)
        self._kinds = {l.id: l.kind for l in lists}

        if chip is None and not needle:
            checks = sum(r.needs_check for r in lib.track_rows(self.conn))
            total = len(lib.track_rows(self.conn))
            self.tree.addTopLevelItem(self._item(f"{ICONS['all']}  All tracks", lib.ALL, f"{total} tracks"))
            self.tree.addTopLevelItem(self._item(f"{ICONS['checks']}  Needs checking", lib.CHECKS,
                                                 f"{checks} tracks"))

        if chip in (None, "playlist", "mix"):
            by_parent: dict[int | None, list] = {}
            for l in lists:
                by_parent.setdefault(l.parent_id, []).append(l)

            def shown(l) -> bool:
                if l.kind == "folder":
                    return any(shown(c) for c in by_parent.get(l.id, [])) or (
                        chip is None and (not needle or needle in l.name.lower()))
                return (chip is None or l.kind == chip) and (not needle or needle in l.name.lower())

            def add(parent, items):
                for l in items:
                    if not shown(l):
                        continue
                    pin = "📌 " if l.pinned else ""
                    sub = "Folder" if l.kind == "folder" else f"{KIND_NAMES[l.kind]} · {l.count} tracks"
                    it = self._item(f"{ICONS[l.kind]}  {pin}{l.name}", lib.View("list", l.id), sub)
                    (parent.addChild(it) if parent else self.tree.addTopLevelItem(it))
                    if l.kind == "folder":
                        add(it, by_parent.get(l.id, []))
                        it.setExpanded(True)
            add(None, by_parent.get(None, []))

        if chip in (None, "source"):
            for s in LS.all_sources(self.conn):
                if needle and needle not in s.name.lower():
                    continue
                self.tree.addTopLevelItem(self._item(f"{ICONS['source']}  {s.name}", lib.View("source", s.id),
                                                     f"Imported folder · {s.count} tracks"))
        self.tree.blockSignals(False)
        self._select_view(self.current, emit=False)

    def _select_view(self, view: lib.View, emit: bool = True) -> None:
        def walk(item):
            if item.data(0, VIEW_ROLE) == view:
                return item
            for i in range(item.childCount()):
                found = walk(item.child(i))
                if found:
                    return found
            return None
        for i in range(self.tree.topLevelItemCount()):
            found = walk(self.tree.topLevelItem(i))
            if found:
                self.tree.blockSignals(not emit)
                self.tree.setCurrentItem(found)
                self.tree.blockSignals(False)
                return

    def select(self, view: lib.View) -> None:
        self._select_view(view)

    def _selected(self) -> None:
        items = self.tree.selectedItems()
        if not items:
            return
        view = items[0].data(0, VIEW_ROLE)
        if view.kind == "list" and self._kinds.get(view.id) == "folder":
            return  # folders just group; keep showing what was shown
        self.current = view
        self.view_changed.emit(view)

    def kind_of(self, list_id: int) -> str | None:
        return self._kinds.get(list_id)

    def user_lists(self) -> list[LS.ListItem]:
        """Playlists and mixes that tracks can be added to."""
        return [l for l in LS.all_lists(self.conn) if l.kind != "folder"]

    # --- actions ------------------------------------------------------------
    def _guard(self, action) -> bool:
        try:
            action()
        except ValueError as exc:
            QMessageBox.warning(self, "BPM Monster", str(exc))
            return False
        return True

    def create(self, kind: str, parent_id: int | None = None, name: str | None = None) -> int | None:
        if name is None:
            name, ok = QInputDialog.getText(self, "BPM Monster", f"{KIND_NAMES[kind]} name:")
            if not ok or not name.strip():
                return None
        new = []
        if self._guard(lambda: new.append(LS.create_list(self.conn, name, kind, parent_id))):
            self.reload()
            if kind != "folder":
                self.select(lib.View("list", new[0]))
            self.lists_changed.emit()
            return new[0]
        return None

    def add_tracks_to(self, list_id: int, track_ids: list[int]) -> None:
        if self._guard(lambda: LS.add_tracks(self.conn, list_id, track_ids)):
            self.reload()
            self.lists_changed.emit()

    def move_into(self, list_id: int, folder_id: int | None) -> None:
        if self._guard(lambda: LS.move_list(self.conn, list_id, folder_id)):
            self.reload()

    def _context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)
        view = item.data(0, VIEW_ROLE) if item else None
        if view and view.kind == "list":
            kind = self._kinds[view.id]
            lid = view.id
            pinned = any(l.pinned for l in LS.all_lists(self.conn) if l.id == lid)
            if kind == "folder":
                for k in ("playlist", "mix", "folder"):
                    menu.addAction(f"New {KIND_NAMES[k].lower()} here", lambda k=k: self.create(k, lid))
                menu.addSeparator()
            menu.addAction("Rename…", lambda: self._rename(lid))
            menu.addAction("Unpin" if pinned else "Pin to top", lambda: self._pin(lid, not pinned))
            if LS.all_lists(self.conn) and any(l.parent_id is not None for l in LS.all_lists(self.conn) if l.id == lid):
                menu.addAction("Move out of folder", lambda: self.move_into(lid, None))
            menu.addSeparator()
            menu.addAction("Delete…", lambda: self._delete(lid))
        elif view and view.kind == "source":
            sid = view.id
            menu.addAction("Remove from sidebar", lambda: self._remove_source(sid))
        else:
            for k in ("playlist", "mix", "folder"):
                menu.addAction(f"New {KIND_NAMES[k].lower()}", lambda k=k: self.create(k))
        if not menu.isEmpty():
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _rename(self, list_id: int) -> None:
        current = next(l.name for l in LS.all_lists(self.conn) if l.id == list_id)
        name, ok = QInputDialog.getText(self, "BPM Monster", "New name:", text=current)
        if ok and self._guard(lambda: LS.rename_list(self.conn, list_id, name)):
            self.reload()

    def _pin(self, list_id: int, pinned: bool) -> None:
        LS.set_pinned(self.conn, list_id, pinned)
        self.reload()

    def _delete(self, list_id: int) -> None:
        l = next(l for l in LS.all_lists(self.conn) if l.id == list_id)
        what = "this folder and everything in it" if l.kind == "folder" else f"“{l.name}”"
        if QMessageBox.question(self, "BPM Monster",
                                f"Delete {what}? Your tracks stay in the library.") != QMessageBox.Yes:
            return
        LS.delete_list(self.conn, list_id)
        if self.current == lib.View("list", list_id) or self.current.kind == "list" and \
                self.current.id not in {x.id for x in LS.all_lists(self.conn)}:
            self.current = lib.ALL
            self.view_changed.emit(lib.ALL)
        self.reload()
        self.lists_changed.emit()

    def _remove_source(self, source_id: int) -> None:
        LS.remove_source(self.conn, source_id)
        if self.current == lib.View("source", source_id):
            self.current = lib.ALL
            self.view_changed.emit(lib.ALL)
        self.reload()
