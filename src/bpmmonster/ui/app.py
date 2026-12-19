# src/bpmmonster/ui/app.py
"""Start the desktop app."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from bpmmonster.store.backup import backup_db
from bpmmonster.ui import theme
from bpmmonster.ui.main_window import MainWindow


ICON = Path(__file__).with_name("assets") / "icon.png"


def _windows_taskbar_identity() -> None:
    """Without this, Windows groups the app under python.exe and shows Python's icon."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("hancy13.bpmmonster")
        except (OSError, AttributeError):
            pass


def run(db_path: Path) -> int:
    _windows_taskbar_identity()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("BPM Monster")
    if ICON.exists():
        from PySide6.QtGui import QIcon
        app.setWindowIcon(QIcon(str(ICON)))
    theme.apply(app)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_db(db_path)
    win = MainWindow(db_path)
    # wide enough for every column incl. Check, but never bigger than the screen
    avail = app.primaryScreen().availableGeometry()
    win.resize(min(1560, avail.width() - 40), min(880, avail.height() - 60))
    win.show()
    win.backfill_albums_if_needed()
    win.update_banner.check()  # background; silent when offline or up to date
    return app.exec()


def main() -> int:
    from bpmmonster.cli import default_db_path
    return run(default_db_path())


if __name__ == "__main__":
    raise SystemExit(main())
