# src/bpmmonster/ui/detail_panel.py
"""Right-hand panel: every candidate for the selected track, and one-click fixes."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QFrame, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget, QAbstractItemView, QHeaderView)

from bpmmonster import library as lib

FIELD_TITLES = {"bpm": "BPM", "key": "Key", "energy": "Energy (1–10)"}


class FieldBox(QFrame):
    def __init__(self, field: str, panel: "DetailPanel"):
        super().__init__()
        self.setObjectName("card")
        self.field = field
        heading = QLabel(FIELD_TITLES[field])
        heading.setObjectName("section")
        self.value_label = QLabel("–")
        self.value_label.setObjectName("bigValue")
        self.info_label = QLabel("")
        self.info_label.setObjectName("muted")
        self.info_label.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setObjectName("candidates")
        self.table.setShowGrid(False)
        self.table.setHorizontalHeaderLabels(["Source", "Value", "Confidence"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMaximumHeight(110)
        self.sources: list[str] = []
        buttons = QHBoxLayout()
        for text, slot in (("Confirm", lambda: panel.confirm(field)),
                           ("Use", lambda: panel.use_selected(field)),
                           ("Edit…", lambda: panel.edit(field)),
                           ("Clear", lambda: panel.clear(field))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            buttons.addWidget(b)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addWidget(heading)
        layout.addWidget(self.value_label)
        layout.addWidget(self.info_label)
        layout.addWidget(self.table)
        layout.addLayout(buttons)

    def show_field(self, fd: lib.FieldDetail, is_manual: bool) -> None:
        self.value_label.setText((fd.resolved or "–") + ("  ✓ yours" if is_manual else ""))
        warnings = ", ".join(lib.FLAG_LABELS.get(f, f) for f in fd.flags)
        self.info_label.setText(f"confidence {fd.confidence:.0%}" + (f" · {warnings}" if warnings else ""))
        self.sources = [c.source for c in fd.candidates]
        self.table.setVisible(bool(fd.candidates))
        self.table.setRowCount(len(fd.candidates))
        for i, c in enumerate(fd.candidates):
            for j, text in enumerate((lib.SOURCE_LABELS.get(c.source, c.source), c.value, f"{c.confidence:.0%}")):
                self.table.setItem(i, j, QTableWidgetItem(text))

    def selected_source(self) -> str | None:
        rows = self.table.selectionModel().selectedRows()
        return self.sources[rows[0].row()] if rows else None


class DetailPanel(QWidget):
    changed = Signal(int)

    def __init__(self, conn: sqlite3.Connection):
        super().__init__()
        self.conn = conn
        self.track_id: int | None = None
        self.title_label = QLabel("Select a track")
        self.title_label.setObjectName("title")
        self.title_label.setWordWrap(True)
        self.sub_label = QLabel("")
        self.sub_label.setWordWrap(True)
        self.sub_label.setObjectName("muted")
        self.boxes = {f: FieldBox(f, self) for f in ("bpm", "key", "energy")}
        self.bpm_box, self.key_box, self.energy_box = self.boxes["bpm"], self.boxes["key"], self.boxes["energy"]
        self.time_combo = QComboBox()
        self.time_combo.addItems(lib.TIME_SIGNATURES)
        self.time_combo.activated.connect(lambda _: self._act(
            lambda: lib.set_time_signature(self.conn, self.track_id, self.time_combo.currentText())))
        self.genre_edit = QLineEdit()
        self.genre_edit.setPlaceholderText("Reggaeton")
        self.genre_edit.editingFinished.connect(self._genre_edited)
        form = QFormLayout()
        form.addRow("Time signature", self.time_combo)
        form.addRow("Genre", self.genre_edit)
        meta = QFrame()
        meta.setObjectName("card")
        meta.setLayout(form)
        form.setContentsMargins(14, 12, 14, 12)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.title_label)
        layout.addWidget(self.sub_label)
        for b in self.boxes.values():
            layout.addWidget(b)
        layout.addWidget(meta)
        layout.addStretch(1)
        self.setEnabled(False)

    def show_track(self, track_id: int | None) -> None:
        self.track_id = track_id
        if track_id is None:
            self.setEnabled(False)
            self.title_label.setText("Select a track")
            return
        d = lib.track_detail(self.conn, track_id)
        self.setEnabled(True)
        r = d.row
        self.title_label.setText(f"{r.artist} – {r.title}" if r.artist else r.title)
        source = "has audio" if r.has_audio else "metadata only"
        reason = (d.status_reason or "").split(":")[0][:60]
        extra = f" · {r.status} ({reason})" if r.status != "ok" else ""
        online = f" · online: {d.lookup.status}" if d.lookup else ""
        self.sub_label.setText(f"{source}{extra}{online}")
        self.sub_label.setToolTip(d.path or '')
        for f, box in self.boxes.items():
            box.show_field(d.fields[f], f in r.manual)
        self.time_combo.setCurrentText(r.time_signature)
        self.genre_edit.setText(r.genre or "")

    def _act(self, action) -> None:
        if self.track_id is None:
            return
        try:
            action()
        except ValueError as exc:
            QMessageBox.warning(self, "BPM Monster", str(exc))
            return
        tid = self.track_id
        self.show_track(tid)
        self.changed.emit(tid)

    def confirm(self, field: str) -> None:
        self._act(lambda: lib.confirm_value(self.conn, self.track_id, field))

    def use_selected(self, field: str) -> None:
        source = self.boxes[field].selected_source()
        if source is None:
            QMessageBox.information(self, "BPM Monster", "Select a row in the table first.")
            return
        self._act(lambda: lib.use_candidate(self.conn, self.track_id, field, source))

    def edit(self, field: str) -> None:
        current = self.boxes[field].value_label.text().split()[0]
        text, ok = QInputDialog.getText(self, "BPM Monster", f"New {FIELD_TITLES[field]}:", text=current)
        if ok and text.strip():
            self._act(lambda: lib.set_manual(self.conn, self.track_id, field, text.strip()))

    def clear(self, field: str) -> None:
        self._act(lambda: lib.clear_manual(self.conn, self.track_id, field))

    def _genre_edited(self) -> None:
        if self.track_id is None:
            return
        current = lib.track_detail(self.conn, self.track_id).row.genre or ""
        if self.genre_edit.text().strip() != current:
            self._act(lambda: lib.set_genre(self.conn, self.track_id, self.genre_edit.text()))
