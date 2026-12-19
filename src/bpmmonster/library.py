# src/bpmmonster/library.py
"""What the UI reads and changes, without any Qt, so it is easy to test."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from bpmmonster.model.values import FIELDS, Candidate, Flag, Source
from bpmmonster.pipeline import resolve_track, set_manual
from bpmmonster.store import lookups as L
from bpmmonster.store import tracks as T

FLAG_LABELS = {
    Flag.HALF_DOUBLE: "½/×2 applied",
    Flag.DISAGREEMENT: "sources disagree",
    Flag.TRIPLET: "2:3 relation",
    Flag.OUTSIDE_GENRE: "outside genre range",
    Flag.LOW_CONFIDENCE: "low confidence",
}
CHECK_FLAGS = {Flag.HALF_DOUBLE, Flag.DISAGREEMENT, Flag.TRIPLET, Flag.OUTSIDE_GENRE}
SOURCE_LABELS = {
    Source.MANUAL: "You",
    Source.ANALYSIS: "Analysis",
    Source.FILE_TAG: "File tag",
    Source.GETSONGBPM: "GetSongBPM",
    Source.SPOTIFY: "Spotify",
}
TIME_SIGNATURES = ("4/4", "3/4")


@dataclass(frozen=True)
class TrackRow:
    id: int
    artist: str
    title: str
    has_audio: bool
    bpm: str | None
    key: str | None
    energy: str | None
    time_signature: str
    genre: str | None
    status: str
    flags: tuple[str, ...]
    manual: frozenset[str]

    @property
    def needs_check(self) -> bool:
        return self.status != "ok" or any(f in CHECK_FLAGS for f in self.flags)


@dataclass(frozen=True)
class FieldDetail:
    field: str
    resolved: str | None
    confidence: float
    flags: tuple[str, ...]
    candidates: list[Candidate]


@dataclass(frozen=True)
class TrackDetail:
    row: TrackRow
    path: str | None
    status_reason: str | None
    fields: dict[str, FieldDetail]
    lookup: L.LookupRecord | None


def _row(conn: sqlite3.Connection, r: sqlite3.Row) -> TrackRow:
    res = T.get_resolved(conn, r["id"])
    cands = T.get_candidates(conn, r["id"])
    flags = tuple(dict.fromkeys(f for v in res.values() for f in v.flags))
    return TrackRow(
        id=r["id"], artist=r["artist"], title=r["title"], has_audio=r["path"] is not None,
        bpm=res["bpm"].value if "bpm" in res else None,
        key=res["key"].value if "key" in res else None,
        energy=res["energy"].value if "energy" in res else None,
        time_signature=r["time_signature"], genre=r["genre"], status=r["status"], flags=flags,
        manual=frozenset(c.field for c in cands if c.source == Source.MANUAL),
    )


@dataclass(frozen=True)
class View:
    """What the track table shows: everything, or one sidebar item."""
    kind: str = "all"          # all | checks | list | source
    id: int | None = None


ALL = View()
CHECKS = View("checks")


def view_track_ids(conn: sqlite3.Connection, view: View) -> list[int] | None:
    """Track ids in the view's own order, or None for the whole library."""
    from bpmmonster.store import lists as LS
    if view.kind == "list":
        return LS.list_track_ids(conn, view.id)
    if view.kind == "source":
        return LS.source_track_ids(conn, view.id)
    return None


def track_rows(conn: sqlite3.Connection, search: str = "", checks_only: bool = False,
               view: View = ALL) -> list[TrackRow]:
    needle = search.strip().lower()
    checks_only = checks_only or view.kind == "checks"
    ids = view_track_ids(conn, view)
    if ids is None:
        source = T.list_tracks(conn)
    else:
        source = [r for r in (T.get_track(conn, i) for i in ids) if r is not None]
    rows = []
    for r in source:
        if needle and needle not in f"{r['artist']} {r['title']} {r['genre'] or ''}".lower():
            continue
        row = _row(conn, r)
        if checks_only and not row.needs_check:
            continue
        rows.append(row)
    return rows


def track_detail(conn: sqlite3.Connection, track_id: int) -> TrackDetail:
    r = T.get_track(conn, track_id)
    if r is None:
        raise ValueError(f"no track with id {track_id}")
    res = T.get_resolved(conn, track_id)
    cands = T.get_candidates(conn, track_id)
    fields = {}
    for f in FIELDS:
        rv = res.get(f)
        fields[f] = FieldDetail(f, rv.value if rv else None, rv.confidence if rv else 0.0,
                                rv.flags if rv else (), [c for c in cands if c.field == f])
    return TrackDetail(_row(conn, r), r["path"], r["status_reason"], fields,
                       L.get_lookup(conn, track_id, Source.GETSONGBPM))


def confirm_value(conn: sqlite3.Connection, track_id: int, field: str) -> None:
    rv = T.get_resolved(conn, track_id).get(field)
    if rv is None or rv.value is None:
        raise ValueError(f"track {track_id} has no {field} to confirm")
    set_manual(conn, track_id, field, rv.value)


def use_candidate(conn: sqlite3.Connection, track_id: int, field: str, source: str) -> None:
    match = [c for c in T.get_candidates(conn, track_id, field) if c.source == source]
    if not match:
        raise ValueError(f"track {track_id} has no {field} from {source}")
    set_manual(conn, track_id, field, match[0].value)


def clear_manual(conn: sqlite3.Connection, track_id: int, field: str) -> None:
    with conn:
        T.delete_candidate(conn, track_id, field, Source.MANUAL)
        resolve_track(conn, track_id)


def set_time_signature(conn: sqlite3.Connection, track_id: int, value: str) -> None:
    if value not in TIME_SIGNATURES:
        raise ValueError(f"time signature must be one of {TIME_SIGNATURES}")
    with conn:
        T.set_track_field(conn, track_id, "time_signature", value)


def set_genre(conn: sqlite3.Connection, track_id: int, genre: str) -> None:
    with conn:
        T.set_track_field(conn, track_id, "genre", genre.strip() or None)
        resolve_track(conn, track_id)  # genre changes the half/double decision
