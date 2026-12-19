"""Copy the database to backups/ at startup, keeping the newest few."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path


def backup_db(db_path: str | Path, keep: int = 5) -> Path | None:
    db_path = Path(db_path)
    if not db_path.exists():
        return None
    bdir = db_path.parent / "backups"
    bdir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = bdir / f"{db_path.stem}-{stamp}.sqlite"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    for old in sorted(bdir.glob(f"{db_path.stem}-*.sqlite"))[:-keep]:
        old.unlink()
    return target
