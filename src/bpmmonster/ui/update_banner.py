"""'New version available' banner, filled by a background check on start."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from bpmmonster import settings, updates


class _Checker(QObject):
    found = Signal(object)  # updates.Release

    def start(self) -> None:
        def run():
            rel = updates.check_for_update(skipped=settings.skipped_version())
            if rel is not None:
                self.found.emit(rel)
        threading.Thread(target=run, daemon=True).start()


class UpdateBanner(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("updateBanner")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.release: updates.Release | None = None
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.notes_btn = QPushButton("What's new")
        self.notes_btn.clicked.connect(self._open_notes)
        self.how_btn = QPushButton("How to update")
        self.how_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(updates.UPDATE_HELP_URL)))
        self.skip_btn = QPushButton("Skip this version")
        self.skip_btn.clicked.connect(self._skip)
        close = QPushButton("✕")
        close.setFixedWidth(34)
        close.setToolTip("Hide until next start")
        close.clicked.connect(self.hide)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 8, 8)
        row.addWidget(self.label, 1)
        for b in (self.notes_btn, self.how_btn, self.skip_btn, close):
            row.addWidget(b)
        self.hide()
        self._checker = _Checker()
        self._checker.found.connect(self.show_release)

    def check(self) -> None:
        if settings.update_check_enabled():
            self._checker.start()

    def show_release(self, rel: updates.Release) -> None:
        self.release = rel
        self.label.setText(f"<b>BPM Monster {rel.version} is available.</b> "
                           f"You have {updates.__version__}. Your library is kept when you update.")
        self.label.setToolTip(rel.notes[:800])
        self.show()

    def _open_notes(self) -> None:
        if self.release and self.release.url:
            QDesktopServices.openUrl(QUrl(self.release.url))

    def _skip(self) -> None:
        if self.release:
            settings.set_skipped_version(self.release.version)
        self.hide()
