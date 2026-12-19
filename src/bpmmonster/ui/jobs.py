# src/bpmmonster/ui/jobs.py
"""Long-running work for the UI: plain functions (conn, progress) -> summary."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

from bpmmonster.lookup.getsongbpm import ATTRIBUTION
from bpmmonster.lookup.run import SearchClient, lookup_pending
from bpmmonster.pipeline import analyze_pending, import_folder
from bpmmonster.store.lists import add_source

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

        results = analyze_pending(conn, workers=workers, on_result=on_result)
        return (f"{rep.added} added, {rep.updated} updated, {rep.relinked} relinked, "
                f"{rep.missing} missing, {len(results)} analysed")
    return run


def lookup_job(client: SearchClient) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        count = 0

        def on_result(row, rec):
            nonlocal count
            count += 1
            progress(f"Online lookup {count}: {row['artist']} - {row['title']} ({rec.status})")

        rep = lookup_pending(conn, client, on_result=on_result)
        return (f"{rep.matched} matched, {rep.suggested} suggestions, {rep.no_match} not found, "
                f"{rep.errors} errors. {ATTRIBUTION}")
    return run


def analyze_job(workers: int | None = None) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        done = 0

        def on_result(r):
            nonlocal done
            done += 1
            progress(f"Analysed {done}: {Path(r.path).name}")

        results = analyze_pending(conn, workers=workers, on_result=on_result)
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
