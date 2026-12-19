"""Cached online lookup results, one row per (track, source)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

RETRY_ERRORS_AFTER_DAYS = 1
RETRY_NO_MATCH_AFTER_DAYS = 30
# Misses from before the smarter search (cleaned titles, main artist) are retried right away.
SEARCH_IMPROVED_AT = "2026-12-19 17:55:00"


@dataclass(frozen=True)
class LookupRecord:
    status: str  # matched | suggested | no_match | error
    match_score: float | None = None
    hit_title: str | None = None
    hit_artist: str | None = None
    hit_bpm: float | None = None
    hit_key: str | None = None
    error: str | None = None


_COLS = ("status", "match_score", "hit_title", "hit_artist", "hit_bpm", "hit_key", "error")


def save_lookup(conn: sqlite3.Connection, track_id: int, source: str, rec: LookupRecord) -> None:
    values = [getattr(rec, c) for c in _COLS]
    conn.execute(
        f"INSERT INTO lookups (track_id, source, {', '.join(_COLS)}) VALUES (?, ?, {', '.join('?' * len(_COLS))}) "
        f"ON CONFLICT(track_id, source) DO UPDATE SET "
        + ", ".join(f"{c} = excluded.{c}" for c in _COLS)
        + ", fetched_at = datetime('now')",
        (track_id, source, *values),
    )


def get_lookup(conn: sqlite3.Connection, track_id: int, source: str) -> LookupRecord | None:
    row = conn.execute(
        f"SELECT {', '.join(_COLS)} FROM lookups WHERE track_id = ? AND source = ?", (track_id, source)
    ).fetchone()
    return LookupRecord(*[row[c] for c in _COLS]) if row else None


def tracks_needing_lookup(conn: sqlite3.Connection, source: str, only_ids=None,
                          force: bool = False) -> list[sqlite3.Row]:
    """Tracks to look up. `only_ids` limits it to those tracks; `force` looks them up again
    even if they were looked up before (the user asked for exactly these)."""
    if only_ids is not None:
        ids = list(only_ids)
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        if force:
            return conn.execute(f"SELECT id, title, artist FROM tracks WHERE title != '' AND id IN ({marks}) "
                                "ORDER BY id", ids).fetchall()
        wanted = set(ids)
        return [r for r in tracks_needing_lookup(conn, source) if r["id"] in wanted]
    return conn.execute(
        "SELECT t.id, t.title, t.artist FROM tracks t "
        "LEFT JOIN lookups l ON l.track_id = t.id AND l.source = ? "
        "WHERE t.title != '' AND (l.track_id IS NULL "
        "  OR (l.status = 'error' AND l.fetched_at < datetime('now', ?)) "
        "  OR (l.status = 'no_match' AND (l.fetched_at < datetime('now', ?) OR l.fetched_at < ?))) "
        "ORDER BY t.id",
        (source, f"-{RETRY_ERRORS_AFTER_DAYS} days", f"-{RETRY_NO_MATCH_AFTER_DAYS} days", SEARCH_IMPROVED_AT),
    ).fetchall()


def list_suggestions(conn: sqlite3.Connection, source: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT l.track_id, t.artist, t.title, l.hit_title, l.hit_artist, l.hit_bpm, l.hit_key, l.match_score "
        "FROM lookups l JOIN tracks t ON t.id = l.track_id "
        "WHERE l.source = ? AND l.status = 'suggested' ORDER BY t.artist, t.title",
        (source,),
    ).fetchall()
