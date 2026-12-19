# src/bpmmonster/ui/app.py
"""Start the desktop app."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from bpmmonster.store.backup import backup_db
from bpmmonster.ui import theme
from bpmmonster.ui.main_window import MainWindow


def run(db_path: Path) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("BPM Monster")
    theme.apply(app)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_db(db_path)
    win = MainWindow(db_path)
    win.resize(1320, 800)
    win.show()
    win.backfill_albums_if_needed()
    win.update_banner.check()  # background; silent when offline or up to date
    return app.exec()


def main() -> int:
    from bpmmonster.cli import default_db_path
    return run(default_db_path())


if __name__ == "__main__":
    raise SystemExit(main())
