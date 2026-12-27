# src/bpmmonster/pipeline.py
"""Wires import → analysis → resolution, plus manual overrides."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from bpmmonster.analysis.analyze import AnalysisResult, analyze_many_retrying, is_transient
from bpmmonster.analysis.energy import scale_energy
from bpmmonster.harmony.camelot import parse_key
from bpmmonster.importers.folder import FileInfo, read_files, scan_folder
from bpmmonster.model.values import FIELDS, Candidate, Source
from bpmmonster.resolve.bpm import POSSIBLE, resolve_bpm
from bpmmonster.resolve.energy import resolve_energy
from bpmmonster.resolve.genres import match_genre
from bpmmonster.resolve.key import resolve_key
from bpmmonster.store import tracks as T

FILE_TAG_CONF = 0.5
ANALYSIS_ENERGY_CONF = 0.6


@dataclass
class ImportReport:
    added: int = 0
    updated: int = 0
    relinked: int = 0
    missing: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)
    track_ids: list[int] = field(default_factory=list)


def import_folder(conn: sqlite3.Connection, root: str | Path) -> ImportReport:
    infos, failures = scan_folder(root)
    rep = ImportReport(failed=list(failures))
    with conn:
        _store_infos(conn, infos, rep)
        rep.missing = T.mark_missing(conn, str(root))
    return rep


def import_files(conn: sqlite3.Connection, paths) -> ImportReport:
    """Add just these songs, leaving the rest of their folder alone."""
    infos, failures = read_files(paths)
    rep = ImportReport(failed=list(failures))
    with conn:
        _store_infos(conn, infos, rep)
        for tid in rep.track_ids:
            resolve_track(conn, tid)  # tags count even if analysis has nothing to do
    return rep


def _store_infos(conn: sqlite3.Connection, infos: list[FileInfo], rep: ImportReport) -> None:
    for info in infos:
        tid, action = T.upsert_file_track(conn, info)
        setattr(rep, action, getattr(rep, action) + 1)
        rep.track_ids.append(tid)
        if info.tag_bpm:
            T.set_candidate(conn, tid, Candidate("bpm", f"{info.tag_bpm:.2f}", Source.FILE_TAG, FILE_TAG_CONF))
        key = parse_key(info.tag_key)
        if key:
            T.set_candidate(conn, tid, Candidate("key", str(key), Source.FILE_TAG, FILE_TAG_CONF))


def analyze_pending(conn: sqlite3.Connection, workers: int | None = None,
                    on_result: Callable[[AnalysisResult], None] | None = None,
                    only_ids=None, force: bool = False) -> list[AnalysisResult]:
    rows = T.tracks_needing_analysis(conn, only_ids, force)
    by_path = {r["path"]: (r["id"], r["file_hash"]) for r in rows}
    def store(r: AnalysisResult) -> None:
        # Saved one by one, so a crash mid-scan keeps everything analysed so far.
        tid, file_hash = by_path[r.path]
        with conn:
            if r.error:
                T.set_status(conn, tid, "failed", r.error)
                if not is_transient(r.error):
                    T.mark_analyzed(conn, tid, file_hash, None)  # don't retry until the file changes
            else:
                T.set_status(conn, tid, "ok", None)
                T.set_candidate(conn, tid, Candidate("bpm", f"{r.bpm:.2f}", Source.ANALYSIS, r.bpm_conf))
                T.set_candidate(conn, tid, Candidate("key", r.key, Source.ANALYSIS, r.key_conf))
                T.mark_analyzed(conn, tid, file_hash, r.energy_raw)
        if on_result:
            on_result(r)

    results = analyze_many_retrying(list(by_path), workers=workers, on_result=store)
    if results:
        with conn:
            rescale_energy(conn)
    if results:
        resolve_all(conn)
    return results


def rescale_energy(conn: sqlite3.Connection) -> None:
    for tid, value in scale_energy(T.all_energy_raw(conn)).items():
        T.set_candidate(conn, tid, Candidate("energy", f"{value:.1f}", Source.ANALYSIS, ANALYSIS_ENERGY_CONF))


def resolve_track(conn: sqlite3.Connection, track_id: int) -> None:
    row = T.get_track(conn, track_id)
    cands = T.get_candidates(conn, track_id)
    genre = match_genre(row["genre"], row["path"])
    T.set_resolved(conn, track_id, "bpm", resolve_bpm(cands, (genre.lo, genre.hi) if genre else None))
    T.set_resolved(conn, track_id, "key", resolve_key(cands))
    T.set_resolved(conn, track_id, "energy", resolve_energy(cands))


def drop_impossible_bpms(conn: sqlite3.Connection) -> int:
    """Libraries saved before impossible BPMs were ignored: decide those tracks again."""
    ids = [r[0] for r in conn.execute(
        "SELECT track_id FROM resolved WHERE field = 'bpm' AND value IS NOT NULL "
        "AND (CAST(value AS REAL) < ? OR CAST(value AS REAL) > ?) AND track_id NOT IN "
        "(SELECT track_id FROM candidates WHERE field = 'bpm' AND source = ?)", (*POSSIBLE, Source.MANUAL))]
    with conn:
        for tid in ids:
            resolve_track(conn, tid)
    return len(ids)


def resolve_all(conn: sqlite3.Connection) -> None:
    with conn:
        for row in T.list_tracks(conn):
            resolve_track(conn, row["id"])


def set_manual(conn: sqlite3.Connection, track_id: int, field_name: str, value: str) -> None:
    if field_name not in FIELDS:
        raise ValueError(f"unknown field {field_name!r}")
    if field_name == "bpm":
        bpm = float(value)
        if not 20 <= bpm <= 300:
            raise ValueError("BPM must be between 20 and 300")
        text = f"{bpm:.2f}"
    elif field_name == "key":
        key = parse_key(value)
        if key is None:
            raise ValueError(f"can't read key {value!r}; use e.g. 8A or Am")
        text = str(key)
    else:
        energy = float(value)
        if not 1 <= energy <= 10:
            raise ValueError("energy must be between 1 and 10")
        text = f"{energy:.1f}"
    with conn:
        T.set_candidate(conn, track_id, Candidate(field_name, text, Source.MANUAL, 1.0))
        resolve_track(conn, track_id)


@dataclass
class StreamImportReport:
    playlists: int = 0
    files: int = 0
    cloud: int = 0
    added: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)


def import_apple(conn: sqlite3.Connection, xml_path, playlist_ids: list[str]) -> StreamImportReport:
    from bpmmonster.importers.apple import parse_library
    from bpmmonster.importers.folder import read_file_info
    from bpmmonster.store import lists as LS
    lib_ = parse_library(xml_path)
    rep = StreamImportReport()
    wanted = [p for p in lib_.playlists if p.persistent_id in set(playlist_ids)]
    touched: set[int] = set()
    for p in wanted:
        ids = []
        for apple_id in p.track_ids:
            t = lib_.tracks[apple_id]
            with conn:
                if t.path:
                    try:
                        info = read_file_info(t.path)
                    except Exception as exc:  # unreadable file: keep it as metadata only
                        rep.failed.append((t.path, f"{type(exc).__name__}: {exc}"))
                        tid, how = T.upsert_meta_track(conn, "apple", t.persistent_id, t.title, t.artist,
                                                       t.duration, t.genre, t.album)
                        rep.cloud += 1
                    else:
                        # the XML holds the user's curated names; the file may have no tags at all
                        info = replace(info, title=t.title or info.title, artist=t.artist or info.artist,
                                       genre=t.genre or info.genre, album=t.album or info.album)
                        tid, how = T.upsert_file_track(conn, info)
                        rep.files += 1
                        if t.bpm:
                            T.set_candidate(conn, tid, Candidate("bpm", f"{t.bpm:.2f}", Source.FILE_TAG,
                                                                 FILE_TAG_CONF))
                else:
                    tid, how = T.upsert_meta_track(conn, "apple", t.persistent_id, t.title, t.artist,
                                                   t.duration, t.genre, t.album)
                    rep.cloud += 1
            rep.added += how == "added"
            ids.append(tid)
            touched.add(tid)
        sid = LS.add_source(conn, "apple", f"{Path(xml_path).resolve()}#{p.persistent_id}", p.name)
        LS.set_source_tracks(conn, sid, ids)
        rep.playlists += 1
    with conn:
        for tid in touched:
            resolve_track(conn, tid)
    return rep


def import_spotify_playlist(conn: sqlite3.Connection, playlist, tracks) -> StreamImportReport:
    from bpmmonster.store import lists as LS
    rep = StreamImportReport(playlists=1)
    ids = []
    with conn:
        for t in tracks:
            tid, how = T.upsert_meta_track(conn, "spotify", t.id, t.title, t.artist, t.duration, None,
                                         getattr(t, "album", None))
            rep.added += how == "added"
            rep.cloud += 1
            ids.append(tid)
    sid = LS.add_source(conn, "spotify", f"playlist:{playlist.id}", playlist.name)
    with conn:
        conn.execute("UPDATE sources SET name = ? WHERE id = ?", (playlist.name, sid))
    LS.set_source_tracks(conn, sid, ids)
    LS.set_source_meta(conn, sid, {"snapshot": playlist.snapshot_id, "playlist_id": playlist.id})
    with conn:
        for tid in ids:
            resolve_track(conn, tid)
    return rep


def backfill_albums(conn: sqlite3.Connection) -> int:
    """Read the album from the file tags of local tracks imported before albums were stored.
    A file without one gets "", so it isn't read again on every start."""
    from bpmmonster.importers.folder import read_file_info
    n = 0
    rows = conn.execute("SELECT id, path FROM tracks WHERE album IS NULL AND path IS NOT NULL "
                        "AND status != 'missing'").fetchall()
    for r in rows:
        try:
            album = read_file_info(r["path"]).album
        except Exception:
            continue
        with conn:
            conn.execute("UPDATE tracks SET album = ? WHERE id = ?", (album or "", r["id"]))
        n += bool(album)
    return n
