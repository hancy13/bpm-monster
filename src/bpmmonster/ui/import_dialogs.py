"""Dialogs for streaming imports: choose playlists, connect Spotify."""
from __future__ import annotations

import secrets
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from bpmmonster import settings
from bpmmonster.importers.spotify import REDIRECT, auth_url, pkce_pair

ID_ROLE = Qt.UserRole + 1


class PlaylistPicker(QDialog):
    """A checkable, filterable list of playlists. items: (id, label, checked)."""

    def __init__(self, items: list[tuple[str, str, bool]], title: str = "Choose playlists", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(460, 520)
        head = QLabel(title)
        head.setObjectName("title")
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter playlists")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._filter)
        self.list = QListWidget()
        for pid, label, checked in items:
            it = QListWidgetItem(label)
            it.setData(ID_ROLE, pid)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if checked else Qt.Unchecked)
            self.list.addItem(it)
        all_b, none_b = QPushButton("Select all"), QPushButton("Select none")
        all_b.clicked.connect(lambda: self.set_all(True))
        none_b.clicked.connect(lambda: self.set_all(False))
        row = QHBoxLayout()
        row.addWidget(all_b)
        row.addWidget(none_b)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Import")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(head)
        lay.addWidget(self.filter)
        lay.addWidget(self.list, 1)
        lay.addLayout(row)
        lay.addWidget(buttons)

    def _items(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def _filter(self, text: str) -> None:
        needle = text.strip().lower()
        for it in self._items():
            it.setHidden(bool(needle) and needle not in it.text().lower())

    def set_all(self, checked: bool) -> None:
        """Ticks or unticks every visible playlist."""
        for it in self._items():
            if not it.isHidden():
                it.setCheckState(Qt.Checked if checked else Qt.Unchecked)

    def selected_ids(self) -> list[str]:
        return [it.data(ID_ROLE) for it in self._items() if it.checkState() == Qt.Checked]


STEPS = [
    'Open <a href="https://developer.spotify.com/dashboard">developer.spotify.com/dashboard</a>.',
    'Create an app (any name; tick "Web API").',
    f"Add the redirect URI <b>{REDIRECT}</b>.",
    "Copy the Client ID here.",
]


class SpotifyConnectDialog(QDialog):
    """Explains the developer-app setup and runs the PKCE login in a background job."""

    def __init__(self, db_path: str | Path, parent=None):
        super().__init__(parent)
        self.db_path = Path(db_path)
        self.runner = None
        self.setWindowTitle("Connect Spotify")
        self.setMinimumWidth(480)
        head = QLabel("Connect Spotify")
        head.setObjectName("title")
        intro = QLabel("BPM Monster reads your playlists through your own free Spotify developer app.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        steps = QLabel("<ol style='margin-left:-20px'>" + "".join(f"<li>{s}</li>" for s in STEPS) + "</ol>")
        steps.setTextFormat(Qt.RichText)
        steps.setOpenExternalLinks(True)
        steps.setWordWrap(True)
        self.client_id = QLineEdit(settings.spotify_client_id() or "")
        self.client_id.setPlaceholderText("Client ID")
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setDefault(True)
        self.connect_btn.clicked.connect(self.start_connect)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(cancel)
        row.addWidget(self.connect_btn)
        lay = QVBoxLayout(self)
        lay.addWidget(head)
        lay.addWidget(intro)
        lay.addWidget(steps)
        lay.addWidget(self.client_id)
        lay.addLayout(row)

    def start_connect(self) -> None:
        from bpmmonster.ui.jobs import spotify_connect_job
        from bpmmonster.ui.worker import JobRunner
        cid = self.client_id.text().strip()
        if not cid:
            self.status.setText("Paste the Client ID first.")
            return
        settings.set_spotify_client_id(cid)
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(16)
        self.connect_btn.setEnabled(False)
        self.status.setText("Log in to Spotify in your browser…")
        self.runner = JobRunner(self.db_path, spotify_connect_job(cid, {"state": state, "verifier": verifier}))
        self.runner.progress.connect(self.status.setText)
        self.runner.finished.connect(lambda _m: self.accept())
        self.runner.failed.connect(self._failed)
        self.runner.start()   # listen before the browser redirects back
        QDesktopServices.openUrl(QUrl(auth_url(cid, challenge, state)))

    def _failed(self, msg: str) -> None:
        self.connect_btn.setEnabled(True)
        self.status.setText(f"Could not connect: {msg}")

    def done(self, r: int) -> None:
        if r == QDialog.Rejected and self.runner and self.runner.is_running():
            # the callback server stops on its own timeout; keep its thread alive past this dialog
            self.runner.finished.disconnect()
            self.runner.failed.disconnect()
            self.runner.setParent(self.parent())
        super().done(r)
