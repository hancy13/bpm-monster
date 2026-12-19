# src/bpmmonster/ui/worker.py
"""Run a job in a background thread with its own SQLite connection."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from bpmmonster.store.db import connect
from bpmmonster.ui.jobs import Job


class _Worker(QObject):
    progress = Signal(str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, db_path: Path, job: Job):
        super().__init__()
        self.db_path = db_path
        self.job = job

    def run(self) -> None:
        conn = connect(self.db_path)
        try:
            self.finished.emit(self.job(conn, self.progress.emit))
        except Exception as exc:  # shown to the user, never crashes the window
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            conn.close()


class JobRunner(QObject):
    progress = Signal(str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, db_path: Path, job: Job):
        super().__init__()
        self._thread = QThread()
        self._worker = _Worker(Path(db_path), job)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self.progress)
        self._worker.finished.connect(self.finished)
        self._worker.failed.connect(self.failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)

    def start(self) -> None:
        self._thread.start()

    def is_running(self) -> bool:
        return self._thread.isRunning()

    def wait(self) -> None:
        self._thread.quit()
        self._thread.wait()
