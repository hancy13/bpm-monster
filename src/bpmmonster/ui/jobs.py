# src/bpmmonster/ui/jobs.py
"""Long-running work for the UI: plain functions (conn, progress) -> summary."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

from bpmmonster.lookup.getsongbpm import ATTRIBUTION
from bpmmonster.lookup.run import SearchClient, lookup_pending
from bpmmonster.pipeline import analyze_pending, import_files, import_folder
from bpmmonster.store.lists import add_source, add_tracks

Progress = Callable[[str], None]
Job = Callable[[sqlite3.Connection, Progress], str]


def scan_job(folder: str | Path, workers: int | None = None) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        progress(f"Scanning {folder}…")
        rep = import_folder(conn, folder)
        add_source(conn, "folder", str(Path(folder).resolve()))
        done = 0

        def on_result(r):
            nonlocal done
            done += 1
            name = Path(r.path).name
            progress(f"Analysed {done}: {name}" + (f" (failed: {r.error})" if r.error else ""))

        from bpmmonster import settings
        results = analyze_pending(conn, workers=workers or settings.analysis_workers(), on_result=on_result)
        return (f"{rep.added} added, {rep.updated} updated, {rep.relinked} relinked, "
                f"{rep.missing} missing, {len(results)} analysed")
    return run


def add_songs_job(paths: list[str], list_id: int | None = None, workers: int | None = None) -> Job:
    """Import single files, put them in the open playlist or mix (if any), then analyse them."""
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        progress(f"Adding {len(paths)} song{'s' if len(paths) != 1 else ''}…")
        rep = import_files(conn, paths)
        if list_id is not None and rep.track_ids:
            add_tracks(conn, list_id, rep.track_ids)
        done = 0

        def on_result(r):
            nonlocal done
            done += 1
            name = Path(r.path).name
            progress(f"Analysed {done}: {name}" + (f" (failed: {r.error})" if r.error else ""))

        from bpmmonster import settings
        results = analyze_pending(conn, workers=workers or settings.analysis_workers(), on_result=on_result,
                                  only_ids=rep.track_ids) if rep.track_ids else []
        known = rep.updated + rep.relinked
        return (f"{rep.added} added" + (f", {known} already in your library" if known else "")
                + f", {len(results)} analysed" + (f", {len(rep.failed)} couldn't be read" if rep.failed else ""))
    return run


def lookup_job(client: SearchClient, only_ids=None, force: bool = False) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        count = 0

        def on_result(row, rec):
            nonlocal count
            count += 1
            progress(f"Online lookup {count}: {row['artist']} - {row['title']} ({rec.status})")

        rep = lookup_pending(conn, client, on_result=on_result, only_ids=only_ids, force=force)
        return (f"{rep.matched} matched, {rep.suggested} suggestions, {rep.no_match} not found, "
                f"{rep.errors} errors. {ATTRIBUTION}")
    return run


def analyze_job(workers: int | None = None, only_ids=None, force: bool = False) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        done = 0

        def on_result(r):
            nonlocal done
            done += 1
            progress(f"Analysed {done}: {Path(r.path).name}")

        from bpmmonster import settings
        results = analyze_pending(conn, workers=workers or settings.analysis_workers(), on_result=on_result,
                                   only_ids=only_ids, force=force)
        failed = sum(1 for r in results if r.error)
        return f"{len(results)} analysed, {failed} failed" if results else "Everything is already analysed"
    return run


def mix_job(list_id: int, s, budget_s: float = 2.0, seed: int = 0) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        from bpmmonster import library as lib
        progress("Building mix order…")
        b = lib.build_mix(conn, list_id, s, budget_s=budget_s, seed=seed)
        return f"Mix built: {len(b.order)} tracks" + (" · " + " · ".join(b.notes) if b.notes else "")
    return run


def _missing_bpm(conn: sqlite3.Connection, track_ids: set[int]) -> int:
    from bpmmonster import library as lib
    return sum(1 for r in lib.track_rows(conn) if r.id in track_ids and not r.bpm)


def _source_ids(conn: sqlite3.Connection, kind: str) -> set[int]:
    from bpmmonster.store import lists as LS
    return {t for s in LS.all_sources(conn) if s.kind == kind for t in LS.source_track_ids(conn, s.id)}


def apple_job(xml_path: str | Path, playlist_ids: list[str]) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        from bpmmonster.pipeline import import_apple
        progress("Reading the Apple Music library…")
        rep = import_apple(conn, xml_path, playlist_ids)
        missing = _missing_bpm(conn, _source_ids(conn, "apple"))
        n = rep.playlists
        return (f"Imported {n} playlist{'s' if n != 1 else ''}: {rep.files} files, {rep.cloud} cloud"
                f" · {missing} without a BPM yet")
    return run


def spotify_client(conn=None):
    """A SpotifyClient from saved settings; refreshed tokens are saved back."""
    from bpmmonster import settings
    from bpmmonster.importers.spotify import SpotifyClient, SpotifyError
    cid, tokens = settings.spotify_client_id(), settings.spotify_tokens()
    if not cid or not tokens:
        raise SpotifyError("Spotify is not connected")
    return SpotifyClient(cid, tokens, settings.set_spotify_tokens)


def spotify_connect_job(client_id: str, out: dict) -> Job:
    """Opens nothing itself: the dialog opens the browser with out['url'] first; this waits for the
    callback, exchanges the code and saves the tokens (never logged)."""
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        from bpmmonster import settings
        from bpmmonster.importers.spotify import exchange_code, wait_for_code
        progress("Waiting for Spotify in your browser…")
        code = wait_for_code(out["state"])
        settings.set_spotify_tokens(exchange_code(client_id, code, out["verifier"]))
        return "Connected to Spotify"
    return run


def spotify_playlists_job(out: list) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        progress("Fetching your Spotify playlists…")
        out.extend(spotify_client().playlists())
        return f"{len(out)} Spotify playlists"
    return run


def spotify_job(playlist_ids: list[str], playlists: dict | None = None, skip_unchanged: bool = False) -> Job:
    """Imports (or re-syncs) Spotify playlists. `playlists` maps id → SpotifyPlaylist if known."""
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        from datetime import date
        from bpmmonster.pipeline import import_spotify_playlist
        from bpmmonster.store import lists as LS
        client = spotify_client()
        known = dict(playlists or {})
        if any(pid not in known for pid in playlist_ids):
            known.update({p.id: p for p in client.playlists()})
        done = skipped = cloud = 0
        for pid in playlist_ids:
            p = known.get(pid)
            if p is None:
                continue
            src = next((s for s in LS.all_sources(conn)
                        if s.kind == "spotify" and s.location == f"playlist:{pid}"), None)
            needs_albums = bool(src) and conn.execute(
                "SELECT 1 FROM source_tracks st JOIN tracks t ON t.id = st.track_id "
                "WHERE st.source_id = ? AND t.album IS NULL LIMIT 1", (src.id,)).fetchone() is not None
            if (skip_unchanged and src and not needs_albums
                    and LS.source_meta(conn, src.id).get("snapshot") == p.snapshot_id):
                skipped += 1
                continue
            progress(f"Importing {p.name}…")
            rep = import_spotify_playlist(conn, p, client.playlist_tracks(pid))
            sid = next(s.id for s in LS.all_sources(conn)
                       if s.kind == "spotify" and s.location == f"playlist:{pid}")
            LS.set_source_meta(conn, sid, {**LS.source_meta(conn, sid), "synced": date.today().isoformat()})
            done += 1
            cloud += rep.cloud
        missing = _missing_bpm(conn, _source_ids(conn, "spotify"))
        msg = f"Imported {done} Spotify playlist{'s' if done != 1 else ''}: {cloud} tracks"
        if skipped:
            msg += f" · {skipped} unchanged"
        return msg + f" · {missing} without a BPM yet"
    return run
