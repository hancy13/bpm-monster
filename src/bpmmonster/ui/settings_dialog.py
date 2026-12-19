# src/bpmmonster/ui/settings_dialog.py
"""Settings: API key, Spotify, score weights, stretch mode."""
from __future__ import annotations

from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QRadioButton, QSpinBox, QVBoxLayout)

from bpmmonster import settings
from bpmmonster.harmony.scoring import Weights


class SettingsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.key_edit = QLineEdit(settings.getsongbpm_key() or "")
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("free at getsongbpm.com/api")
        w = settings.weights()
        self.spins = {}
        form = QFormLayout()
        form.addRow("GetSongBPM API key", self.key_edit)
        self.spotify_id = QLineEdit(settings.spotify_client_id() or "")
        self.spotify_id.setPlaceholderText("from developer.spotify.com/dashboard")
        self.disconnect_btn = QPushButton("Disconnect Spotify")
        self.disconnect_btn.setEnabled(settings.spotify_tokens() is not None)
        self.disconnect_btn.clicked.connect(self.disconnect_spotify)
        sp_row = QHBoxLayout()
        sp_row.addWidget(self.spotify_id, 1)
        sp_row.addWidget(self.disconnect_btn)
        form.addRow("Spotify Client ID", sp_row)
        from PySide6.QtWidgets import QComboBox
        self.workers = QComboBox()
        self.workers.addItem("Automatic (based on free memory)", None)
        for n in (1, 2, 3, 4):
            self.workers.addItem(f"{n} at a time" + ("  (slowest, least memory)" if n == 1 else ""), n)
        self.workers.setCurrentIndex(max(0, self.workers.findData(settings.analysis_workers())))
        form.addRow("Songs analysed at once", self.workers)
        form.addRow(QLabel("Pair score weights (relative)"))
        from bpmmonster.harmony.scoring import ENERGY_ENABLED
        rows = (("key", "Key"), ("bpm", "BPM")) + ((("energy", "Energy"),) if ENERGY_ENABLED else ()) + (("tags", "Tags / genre"),)
        for name, label in rows:
            sp = QSpinBox()
            sp.setRange(0, 100)
            sp.setValue(int(getattr(w, name)))
            self.spins[name] = sp
            form.addRow(label, sp)
        self.pitch = QRadioButton("Pitch follows tempo (vinyl, FL Studio default)")
        self.keylock = QRadioButton("Key lock (key stays the same)")
        group = QButtonGroup(self)
        group.addButton(self.pitch)
        group.addButton(self.keylock)
        (self.keylock if settings.stretch_mode() == "keylock" else self.pitch).setChecked(True)
        form.addRow("When a track is stretched", self.pitch)
        form.addRow("", self.keylock)
        from PySide6.QtWidgets import QCheckBox
        from bpmmonster import __version__
        self.check_updates = QCheckBox("Check for new versions when the app starts")
        self.check_updates.setChecked(settings.update_check_enabled())
        form.addRow(f"Version {__version__}", self.check_updates)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def save(self) -> None:
        settings.set_analysis_workers(self.workers.currentData())
        settings.set_update_check_enabled(self.check_updates.isChecked())
        if self.key_edit.text().strip():
            settings.set_getsongbpm_key(self.key_edit.text())
        if self.spotify_id.text().strip() != (settings.spotify_client_id() or ""):
            settings.set_spotify_client_id(self.spotify_id.text().strip())
        settings.set_weights(Weights(**{k: float(sp.value()) for k, sp in self.spins.items()}))
        settings.set_stretch_mode("keylock" if self.keylock.isChecked() else "pitch")

    def disconnect_spotify(self) -> None:
        settings.clear_spotify_tokens()
        self.disconnect_btn.setEnabled(False)

    def _accept(self) -> None:
        self.save()
        self.accept()
