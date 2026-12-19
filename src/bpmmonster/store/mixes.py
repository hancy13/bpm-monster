"""Mix settings and locks. The order itself is the mix's list_tracks."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass

from bpmmonster.store import lists as LS


@dataclass(frozen=True)
class MixSettings:
    start_bpm: float = 100.0
    end_bpm: float = 128.0
    length: int = 20
    shape: str = "linear"
    energy_rising: bool = True
    pool: str = "self"          # self | all | list:<id> | source:<id>


def get_settings(conn: sqlite3.Connection, list_id: int) -> MixSettings:
    row = conn.execute("SELECT data FROM mix_settings WHERE list_id = ?", (list_id,)).fetchone()
    if not row:
        return MixSettings()
    data = json.loads(row[0])
    known = MixSettings.__dataclass_fields__
    return MixSettings(**{k: v for k, v in data.items() if k in known})


def save_settings(conn: sqlite3.Connection, list_id: int, s: MixSettings) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO mix_settings (list_id, data) VALUES (?, ?)",
                     (list_id, json.dumps(asdict(s))))


def set_order(conn: sqlite3.Connection, list_id: int, track_ids: list[int]) -> None:
    with conn:
        conn.execute("DELETE FROM list_tracks WHERE list_id = ?", (list_id,))
        conn.executemany("INSERT INTO list_tracks (list_id, track_id, position) VALUES (?, ?, ?)",
                         [(list_id, t, i) for i, t in enumerate(track_ids)])
        conn.execute("DELETE FROM mix_locks WHERE list_id = ? AND track_id NOT IN "
                     "(SELECT track_id FROM list_tracks WHERE list_id = ?)", (list_id, list_id))


def set_lock(conn: sqlite3.Connection, list_id: int, track_id: int, locked: bool) -> None:
    with conn:
        if locked:
            conn.execute("INSERT OR IGNORE INTO mix_locks (list_id, track_id) VALUES (?, ?)", (list_id, track_id))
        else:
            conn.execute("DELETE FROM mix_locks WHERE list_id = ? AND track_id = ?", (list_id, track_id))


def locks(conn: sqlite3.Connection, list_id: int) -> dict[int, int]:
    locked = {r[0] for r in conn.execute("SELECT track_id FROM mix_locks WHERE list_id = ?", (list_id,))}
    return {i: t for i, t in enumerate(LS.list_track_ids(conn, list_id)) if t in locked}
