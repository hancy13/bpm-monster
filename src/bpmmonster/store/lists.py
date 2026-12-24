"""Playlists, mixes and folders (the library sidebar), plus imported sources."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

KINDS = ("playlist", "mix", "folder")


@dataclass(frozen=True)
class ListItem:
    id: int
    name: str
    kind: str
    parent_id: int | None
    pinned: bool
    count: int


@dataclass(frozen=True)
class SourceItem:
    id: int
    kind: str
    location: str
    name: str
    count: int


def create_list(conn: sqlite3.Connection, name: str, kind: str, parent_id: int | None = None) -> int:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    name = name.strip()
    if not name:
        raise ValueError("name can't be empty")
    if parent_id is not None:
        parent = conn.execute("SELECT kind FROM lists WHERE id = ?", (parent_id,)).fetchone()
        if parent is None or parent["kind"] != "folder":
            raise ValueError("items can only go inside a folder")
    with conn:
        return conn.execute("INSERT INTO lists (name, kind, parent_id) VALUES (?, ?, ?)",
                            (name, kind, parent_id)).lastrowid


def rename_list(conn: sqlite3.Connection, list_id: int, name: str) -> None:
    if not name.strip():
        raise ValueError("name can't be empty")
    with conn:
        conn.execute("UPDATE lists SET name = ? WHERE id = ?", (name.strip(), list_id))


def delete_list(conn: sqlite3.Connection, list_id: int) -> None:
    """Deletes the list (and everything inside a folder). Tracks stay in the library."""
    with conn:
        conn.execute("DELETE FROM lists WHERE id = ?", (list_id,))


def set_pinned(conn: sqlite3.Connection, list_id: int, pinned: bool) -> None:
    with conn:
        conn.execute("UPDATE lists SET pinned = ? WHERE id = ?", (int(pinned), list_id))


def move_list(conn: sqlite3.Connection, list_id: int, parent_id: int | None) -> None:
    if parent_id is not None:
        # refuse moving a folder into itself or its own children
        cur = parent_id
        while cur is not None:
            if cur == list_id:
                raise ValueError("can't move a folder inside itself")
            row = conn.execute("SELECT kind, parent_id FROM lists WHERE id = ?", (cur,)).fetchone()
            if row is None or (cur == parent_id and row["kind"] != "folder"):
                raise ValueError("items can only go inside a folder")
            cur = row["parent_id"]
    with conn:
        conn.execute("UPDATE lists SET parent_id = ? WHERE id = ?", (parent_id, list_id))


def all_lists(conn: sqlite3.Connection) -> list[ListItem]:
    rows = conn.execute(
        """SELECT l.*, (SELECT COUNT(*) FROM list_tracks lt WHERE lt.list_id = l.id) AS n
           FROM lists l ORDER BY l.pinned DESC, l.kind = 'folder' DESC, lower(l.name)""").fetchall()
    return [ListItem(r["id"], r["name"], r["kind"], r["parent_id"], bool(r["pinned"]), r["n"]) for r in rows]


def _check_not_folder(conn, list_id):
    row = conn.execute("SELECT kind FROM lists WHERE id = ?", (list_id,)).fetchone()
    if row is None:
        raise ValueError(f"no list {list_id}")
    if row["kind"] == "folder":
        raise ValueError("folders hold playlists, not tracks")


def add_tracks(conn: sqlite3.Connection, list_id: int, track_ids: list[int]) -> int:
    """Appends tracks in order, skipping ones already there. Returns how many were added."""
    _check_not_folder(conn, list_id)
    with conn:
        pos = conn.execute("SELECT COALESCE(MAX(position), -1) FROM list_tracks WHERE list_id = ?",
                           (list_id,)).fetchone()[0]
        added = 0
        for tid in track_ids:
            pos += 1
            cur = conn.execute("INSERT OR IGNORE INTO list_tracks (list_id, track_id, position) VALUES (?, ?, ?)",
                               (list_id, tid, pos))
            added += cur.rowcount
        return added


def remove_tracks(conn: sqlite3.Connection, list_id: int, track_ids: list[int]) -> None:
    with conn:
        conn.executemany("DELETE FROM list_tracks WHERE list_id = ? AND track_id = ?",
                         [(list_id, t) for t in track_ids])


def list_track_ids(conn: sqlite3.Connection, list_id: int) -> list[int]:
    return [r[0] for r in conn.execute(
        "SELECT track_id FROM list_tracks WHERE list_id = ? ORDER BY position", (list_id,))]


def add_source(conn: sqlite3.Connection, kind: str, location: str, name: str | None = None) -> int:
    with conn:
        conn.execute("INSERT OR IGNORE INTO sources (kind, location, name) VALUES (?, ?, ?)",
                     (kind, location, name or Path(location).name or location))
        return conn.execute("SELECT id FROM sources WHERE kind = ? AND location = ?",
                            (kind, location)).fetchone()[0]


def _folder_prefix(location: str) -> str:
    p = str(Path(location).resolve())
    return p if p.endswith(("\\", "/")) else p + ("\\" if "\\" in p else "/")


def source_track_ids(conn: sqlite3.Connection, source_id: int) -> list[int]:
    s = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
    if s is None:
        return []
    if s["kind"] != "folder":
        return [r[0] for r in conn.execute(
            "SELECT track_id FROM source_tracks WHERE source_id = ? ORDER BY position", (source_id,))]
    prefix = _folder_prefix(s["location"])
    return [r[0] for r in conn.execute(
        "SELECT id FROM tracks WHERE substr(path, 1, ?) = ? ORDER BY lower(artist), lower(title)",
        (len(prefix), prefix))]


def set_source_tracks(conn: sqlite3.Connection, source_id: int, track_ids: list[int]) -> None:
    with conn:
        conn.execute("DELETE FROM source_tracks WHERE source_id = ?", (source_id,))
        conn.executemany("INSERT OR IGNORE INTO source_tracks (source_id, track_id, position) VALUES (?, ?, ?)",
                         [(source_id, t, i) for i, t in enumerate(track_ids)])


def source_meta(conn: sqlite3.Connection, source_id: int) -> dict:
    row = conn.execute("SELECT meta FROM sources WHERE id = ?", (source_id,)).fetchone()
    return json.loads(row[0]) if row and row[0] else {}


def set_source_meta(conn: sqlite3.Connection, source_id: int, meta: dict) -> None:
    with conn:
        conn.execute("UPDATE sources SET meta = ? WHERE id = ?", (json.dumps(meta), source_id))


def all_sources(conn: sqlite3.Connection) -> list[SourceItem]:
    rows = conn.execute("SELECT * FROM sources ORDER BY lower(name)").fetchall()
    return [SourceItem(r["id"], r["kind"], r["location"], r["name"], len(source_track_ids(conn, r["id"])))
            for r in rows]


def rename_source(conn: sqlite3.Connection, source_id: int, name: str) -> None:
    """Display name only; re-syncing keeps it (add_source never overwrites a name)."""
    name = name.strip()
    if not name:
        raise ValueError("Name can't be empty.")
    with conn:
        conn.execute("UPDATE sources SET name = ? WHERE id = ?", (name, source_id))


def remove_source(conn: sqlite3.Connection, source_id: int) -> None:
    """Forgets the source in the sidebar. Its tracks stay in the library."""
    with conn:
        conn.execute("DELETE FROM sources WHERE id = ?", (source_id,))


def backfill_sources(conn: sqlite3.Connection) -> None:
    """Libraries scanned before sources existed: add their common folder once."""
    if conn.execute("SELECT 1 FROM sources LIMIT 1").fetchone():
        return
    paths = [r[0] for r in conn.execute("SELECT path FROM tracks WHERE path IS NOT NULL")]
    if not paths:
        return
    import os
    try:
        common = os.path.commonpath(paths)
    except ValueError:  # different drives
        return
    if os.path.isfile(common):
        common = os.path.dirname(common)
    add_source(conn, "folder", common)


def move_tracks(conn: sqlite3.Connection, list_id: int, track_ids: list[int], to_index: int) -> None:
    """Move tracks (keeping their relative order) so the first lands at to_index."""
    current = list_track_ids(conn, list_id)
    moving = [t for t in current if t in set(track_ids)]
    rest = [t for t in current if t not in set(track_ids)]
    before = sum(1 for t in current[:to_index] if t not in set(track_ids))
    new = rest[:before] + moving + rest[before:]
    with conn:
        conn.executemany("UPDATE list_tracks SET position = ? WHERE list_id = ? AND track_id = ?",
                         [(i, list_id, t) for i, t in enumerate(new)])


def insert_after(conn: sqlite3.Connection, list_id: int, anchor_id: int | None, track_id: int) -> None:
    """Put `track_id` right after `anchor_id` (or at the end if the anchor isn't in the list).
    A track already in the list moves there instead of being added twice."""
    add_tracks(conn, list_id, [track_id])
    order = [t for t in list_track_ids(conn, list_id) if t != track_id]
    at = order.index(anchor_id) + 1 if anchor_id in order else len(order)
    order.insert(at, track_id)
    with conn:
        conn.executemany("UPDATE list_tracks SET position = ? WHERE list_id = ? AND track_id = ?",
                         [(i, list_id, t) for i, t in enumerate(order)])
