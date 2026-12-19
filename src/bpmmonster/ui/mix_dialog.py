# src/bpmmonster/ui/mix_dialog.py
"""Build mix order: pool, BPM curve, length and search time."""
from __future__ import annotations

import sqlite3

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QLabel, QSpinBox, QVBoxLayout)

from bpmmonster.ordering.curve import SHAPES
from bpmmonster.store import lists as LS
from bpmmonster.store.mixes import MixSettings


class MixDialog(QDialog):
    def __init__(self, conn: sqlite3.Connection, list_id: int, current: MixSettings, mix_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Build mix order")
        self.mix_count = mix_count
        self.pool = QComboBox()
        self.pool.addItem("This mix's tracks", "self")
        self.pool.addItem("Whole library", "all")
        for l in LS.all_lists(conn):
            if l.id != list_id and l.kind in ("playlist", "mix"):
                self.pool.addItem(f"{l.kind.capitalize()}: {l.name}", f"list:{l.id}")
        for s in LS.all_sources(conn):
            self.pool.addItem(f"Folder: {s.name}", f"source:{s.id}")
        i = self.pool.findData(current.pool)
        self.pool.setCurrentIndex(max(i, 0))
        self.start = self._bpm(current.start_bpm)
        self.end = self._bpm(current.end_bpm)
        self.length = QSpinBox()
        self.length.setRange(2, 200)
        self.length.setValue(current.length)
        self.shape = QComboBox()
        self.shape.addItems(SHAPES)
        self.shape.setCurrentText(current.shape if current.shape in SHAPES else SHAPES[0])
        self.shape.setToolTip("Curves go from Start to End BPM. 'Best match' ignores them and just "
                              "chains the tracks that mix best into each other.")
        self.shape.currentTextChanged.connect(self._shape_changed)
        self.energy = QCheckBox("Energy rising")
        self.energy.setChecked(current.energy_rising)
        self.search_time = QSpinBox()
        self.search_time.setRange(1, 10)
        self.search_time.setValue(2)
        self.search_time.setSuffix(" s")
        self.warning = QLabel("")
        self.warning.setObjectName("muted")
        form = QFormLayout()
        form.addRow("Pool", self.pool)
        form.addRow("Start BPM", self.start)
        form.addRow("End BPM", self.end)
        form.addRow("Tracks", self.length)
        form.addRow("Shape", self.shape)
        from bpmmonster.harmony.scoring import ENERGY_ENABLED
        if ENERGY_ENABLED:
            form.addRow("", self.energy)
        else:
            self.energy.hide()
        form.addRow("Search time", self.search_time)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.warning)
        lay.addWidget(btns)
        self.pool.currentIndexChanged.connect(self._update_warning)
        self.length.valueChanged.connect(self._update_warning)
        self._update_warning()
        self._shape_changed(self.shape.currentText())

    def _shape_changed(self, shape: str) -> None:
        from bpmmonster.ordering.curve import FREE_SHAPES
        free = shape in FREE_SHAPES
        self.start.setEnabled(not free)
        self.end.setEnabled(not free)

    @staticmethod
    def _bpm(v: float) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(60, 200)
        s.setDecimals(0)
        s.setValue(v)
        return s

    def _update_warning(self) -> None:
        drop = self.mix_count - self.length.value()
        show = self.pool.currentData() == "self" and drop > 0
        self.warning.setText(f"{drop} tracks will drop out of this mix" if show else "")
        self.warning.setVisible(show)

    def settings(self) -> MixSettings:
        return MixSettings(self.start.value(), self.end.value(), self.length.value(), self.shape.currentText(),
                           self.energy.isChecked(), self.pool.currentData())

    def budget(self) -> float:
        return float(self.search_time.value())
