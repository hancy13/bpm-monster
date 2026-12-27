"""Queries for tracks, candidates and resolved values. Callers own transactions."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Protocol

from bpmmonster.model.values import Candidate, Resolved


class FileInfoLike(Protocol):
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None
    genre: str | None


def upsert_file_track(conn: sqlite3.Connection, info: FileInfoLike) -> tuple[int, str]:
    """Return (track_id, 'added' | 'updated' | 'relinked')."""
    row = conn.execute("SELECT id FROM tracks WHERE path = ?", (info.path,)).fetchone()
    if row:
        conn.execute(
            "UPDATE tracks SET file_hash = ?, duration = ?, genre = COALESCE(genre, ?), "
            "album = COALESCE(?, album), "
            "status = CASE WHEN status = 'missing' THEN 'ok' ELSE status END WHERE id = ?",
            (info.file_hash, info.duration, info.genre, getattr(info, "album", None), row["id"]),
        )
        return row["id"], "updated"
    for cand in conn.execute("SELECT id, path FROM tracks WHERE file_hash = ?", (info.file_hash,)):
        if cand["path"] and not os.path.exists(cand["path"]):
            conn.execute(
                "UPDATE tracks SET path = ?, status = 'ok', status_reason = NULL WHERE id = ?",
                (info.path, cand["id"]),
            )
            return cand["id"], "relinked"
    cur = conn.execute(
        "INSERT INTO tracks (title, artist, duration, path, file_hash, genre, album) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (info.title, info.artist, info.duration, info.path, info.file_hash, info.genre, getattr(info, "album", None)),
    )
    return cur.lastrowid, "added"


def delete_tracks(conn: sqlite3.Connection, track_ids: list[int]) -> None:
    """Removes tracks from the library, and from every playlist and mix (cascades). Files on disk are untouched."""
    with conn:
        conn.executemany("DELETE FROM tracks WHERE id = ?", [(t,) for t in track_ids])


def get_track(conn: sqlite3.Connection, track_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()


def get_track_by_path(conn: sqlite3.Connection, path: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM tracks WHERE path = ?", (path,)).fetchone()


def list_tracks(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM tracks ORDER BY artist, title").fetchall()


def set_candidate(conn: sqlite3.Connection, track_id: int, c: Candidate) -> None:
    conn.execute(
        "INSERT INTO candidates (track_id, field, source, value, confidence) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(track_id, field, source) DO UPDATE SET value = excluded.value, "
        "confidence = excluded.confidence, created_at = datetime('now')",
        (track_id, c.field, c.source, c.value, c.confidence),
    )


def get_candidates(conn: sqlite3.Connection, track_id: int, field: str | None = None) -> list[Candidate]:
    sql = "SELECT field, value, source, confidence FROM candidates WHERE track_id = ?"
    args: tuple = (track_id,)
    if field:
        sql += " AND field = ?"
        args += (field,)
    sql += " ORDER BY field, source"
    return [Candidate(r["field"], r["value"], r["source"], r["confidence"]) for r in conn.execute(sql, args)]


def set_resolved(conn: sqlite3.Connection, track_id: int, field: str, r: Resolved) -> None:
    conn.execute(
        "INSERT INTO resolved (track_id, field, value, confidence, flags) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(track_id, field) DO UPDATE SET value = excluded.value, "
        "confidence = excluded.confidence, flags = excluded.flags",
        (track_id, field, r.value, r.confidence, ",".join(r.flags)),
    )


def get_resolved(conn: sqlite3.Connection, track_id: int) -> dict[str, Resolved]:
    rows = conn.execute("SELECT field, value, confidence, flags FROM resolved WHERE track_id = ?", (track_id,))
    return {
        r["field"]: Resolved(r["value"], r["confidence"], tuple(f for f in r["flags"].split(",") if f))
        for r in rows
    }


def values_for(conn: sqlite3.Connection, ids) -> dict[int, tuple[dict[str, Resolved], list[Candidate], list[str]]]:
    """get_resolved, get_candidates and get_tags for many tracks at once: 3 queries instead of 3 per track."""
    import json
    ids = list(ids)
    out: dict = {i: ({}, [], []) for i in ids}
    arg = (json.dumps(ids),)
    where = "WHERE track_id IN (SELECT value FROM json_each(?))"
    for r in conn.execute(f"SELECT track_id, field, value, confidence, flags FROM resolved {where}", arg):
        out[r["track_id"]][0][r["field"]] = Resolved(
            r["value"], r["confidence"], tuple(f for f in r["flags"].split(",") if f))
    for r in conn.execute(f"SELECT track_id, field, value, source, confidence FROM candidates {where} "
                          "ORDER BY field, source", arg):
        out[r["track_id"]][1].append(Candidate(r["field"], r["value"], r["source"], r["confidence"]))
    for r in conn.execute(f"SELECT track_id, tag FROM track_tags {where} ORDER BY tag", arg):
        out[r["track_id"]][2].append(r["tag"])
    return out


def get_tracks(conn: sqlite3.Connection, ids) -> list[sqlite3.Row]:
    """The tracks with these ids, in the same order; unknown ids are left out."""
    import json
    ids = list(ids)
    found = {r["id"]: r for r in conn.execute(
        "SELECT * FROM tracks WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
    return [found[i] for i in ids if i in found]


def tracks_needing_analysis(conn: sqlite3.Connection, only_ids=None, force: bool = False) -> list[sqlite3.Row]:
    """Local tracks to analyse. With `only_ids` + `force`, exactly those (that have a file)."""
    if only_ids is not None:
        ids = list(only_ids)
        if not ids:
            return []
        if force:
            marks = ",".join("?" * len(ids))
            return conn.execute(f"SELECT id, path, file_hash FROM tracks WHERE path IS NOT NULL "
                                f"AND status != 'missing' AND id IN ({marks}) ORDER BY id", ids).fetchall()
        wanted = set(ids)
        return [r for r in tracks_needing_analysis(conn) if r["id"] in wanted]
    return conn.execute(
        "SELECT id, path, file_hash FROM tracks WHERE path IS NOT NULL AND status != 'missing' "
        "AND (analyzed_hash IS NULL OR analyzed_hash != file_hash "
        "     OR (status = 'failed' AND status_reason LIKE 'MemoryError%')) ORDER BY id"
    ).fetchall()


def mark_analyzed(conn: sqlite3.Connection, track_id: int, file_hash: str, energy_raw: float | None) -> None:
    conn.execute(
        "UPDATE tracks SET analyzed_hash = ?, energy_raw = ? WHERE id = ?",
        (file_hash, energy_raw, track_id),
    )


def set_status(conn: sqlite3.Connection, track_id: int, status: str, reason: str | None) -> None:
    conn.execute("UPDATE tracks SET status = ?, status_reason = ? WHERE id = ?", (status, reason, track_id))


def all_energy_raw(conn: sqlite3.Connection) -> dict[int, float]:
    rows = conn.execute("SELECT id, energy_raw FROM tracks WHERE energy_raw IS NOT NULL")
    return {r["id"]: r["energy_raw"] for r in rows}


def mark_missing(conn: sqlite3.Connection, root: str) -> int:
    """Mark tracks under `root` whose file no longer exists. Returns how many."""
    root_res = str(Path(root).resolve())
    count = 0
    rows = conn.execute("SELECT id, path FROM tracks WHERE path IS NOT NULL AND status != 'missing'").fetchall()
    for r in rows:
        if r["path"].startswith(root_res) and not os.path.exists(r["path"]):
            set_status(conn, r["id"], "missing", "file not found")
            count += 1
    return count


EDITABLE_TRACK_FIELDS = {"time_signature", "genre", "allow_hard_cut", "stretch_mode", "title", "artist"}


def delete_candidate(conn: sqlite3.Connection, track_id: int, field: str, source: str) -> None:
    conn.execute("DELETE FROM candidates WHERE track_id = ? AND field = ? AND source = ?", (track_id, field, source))


def set_track_field(conn: sqlite3.Connection, track_id: int, column: str, value) -> None:
    if column not in EDITABLE_TRACK_FIELDS:
        raise ValueError(f"{column!r} can't be edited")
    conn.execute(f"UPDATE tracks SET {column} = ? WHERE id = ?", (value, track_id))


def get_tags(conn: sqlite3.Connection, track_id: int) -> list[str]:
    return [r[0] for r in conn.execute("SELECT tag FROM track_tags WHERE track_id = ? ORDER BY tag", (track_id,))]


def set_tags(conn: sqlite3.Connection, track_id: int, tags) -> None:
    clean = sorted({t.strip().lower() for t in tags if t and t.strip()})
    conn.execute("DELETE FROM track_tags WHERE track_id = ?", (track_id,))
    conn.executemany("INSERT INTO track_tags (track_id, tag) VALUES (?, ?)", [(track_id, t) for t in clean])


META_ID_COLUMNS = {"spotify": "spotify_id", "apple": "apple_id"}


def upsert_meta_track(conn: sqlite3.Connection, kind: str, ext_id: str, title: str, artist: str,
                      duration: float | None, genre: str | None, album: str | None = None) -> tuple[int, str]:
    """A track known from a streaming service. Returns (track_id, 'added' | 'updated')."""
    col = META_ID_COLUMNS.get(kind)
    if col is None:
        raise ValueError(f"unknown streaming source {kind!r}")
    row = conn.execute(f"SELECT id FROM tracks WHERE {col} = ?", (ext_id,)).fetchone()
    if row:
        conn.execute("UPDATE tracks SET title = ?, artist = ?, duration = COALESCE(?, duration), "
                     "genre = COALESCE(?, genre), album = COALESCE(?, album) WHERE id = ?",
                     (title, artist, duration, genre, album, row["id"]))
        return row["id"], "updated"
    cur = conn.execute(f"INSERT INTO tracks (title, artist, duration, genre, album, {col}) VALUES (?, ?, ?, ?, ?, ?)",
                       (title, artist, duration, genre, album, ext_id))
    return cur.lastrowid, "added"
