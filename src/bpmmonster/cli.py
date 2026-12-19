# src/bpmmonster/cli.py
"""Small debug CLI for the engine (the real UI comes in milestone 2)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import platformdirs

from bpmmonster import settings
from bpmmonster.golden import golden_report
from bpmmonster.lookup.getsongbpm import ATTRIBUTION, GetSongBPM, LookupFailed
from bpmmonster.lookup.run import accept_suggestion, lookup_pending
from bpmmonster.model.values import FIELDS, Source
from bpmmonster.pipeline import analyze_pending, import_folder, set_manual
from bpmmonster.store import lookups as L
from bpmmonster.store import tracks as T
from bpmmonster.store.backup import backup_db
from bpmmonster.store.db import connect


def default_db_path() -> Path:
    return Path(platformdirs.user_data_dir("bpmmonster", appauthor=False)) / "library.sqlite"


def cmd_scan(conn, args) -> int:
    rep = import_folder(conn, args.folder)
    print(f"{rep.added} added, {rep.updated} updated, {rep.relinked} relinked, {rep.missing} missing")
    for path, reason in rep.failed:
        print(f"  skipped {path}: {reason}")

    def progress(r):
        status = f"error: {r.error}" if r.error else f"{r.bpm:.1f} BPM, {r.key}"
        print(f"  analysed {Path(r.path).name}: {status}")

    results = analyze_pending(conn, workers=args.workers, on_result=progress)
    print(f"{len(results)} analysed")
    return 0


def cmd_list(conn, args) -> int:
    for row in T.list_tracks(conn):
        res = T.get_resolved(conn, row["id"])
        flags = sorted({f for r in res.values() for f in r.flags})
        if row["status"] != "ok":
            flags.insert(0, row["status"])
        if args.checks and not flags:
            continue
        name = f"{row['artist']} - {row['title']}" if row["artist"] else row["title"]
        bpm = res["bpm"].value if "bpm" in res and res["bpm"].value else "-"
        key = res["key"].value if "key" in res and res["key"].value else "-"
        energy = res["energy"].value if "energy" in res and res["energy"].value else "-"
        print(f"{row['id']:>4}  {name[:44]:<44}  {bpm:>7}  {key:>4}  {energy:>4}  {row['time_signature']}  {' '.join(flags)}")
    return 0


def cmd_set(conn, args) -> int:
    if T.get_track(conn, args.track_id) is None:
        print(f"no track with id {args.track_id}", file=sys.stderr)
        return 2
    try:
        set_manual(conn, args.track_id, args.field, args.value)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"track {args.track_id}: {args.field} set to {args.value} (manual)")
    return 0


def cmd_golden(conn, args) -> int:
    rep = golden_report(conn, args.csv)
    for r in rep.rows:
        if r.bpm_ok is False or r.key_ok is False:
            print(f"  {r.title}: BPM {r.got_bpm} (expected {r.expected_bpm}), key {r.got_key} (expected {r.expected_key})")
    for path in rep.not_found:
        print(f"  not in library: {path}")
    print(f"BPM {rep.bpm_correct}/{rep.bpm_total}, key {rep.key_correct}/{rep.key_total}")
    return 0


def cmd_set_key(conn, args) -> int:
    settings.set_getsongbpm_key(args.key)
    print(f"GetSongBPM key saved to {settings.settings_path()}")
    return 0


def cmd_lookup(conn, args) -> int:
    key = settings.getsongbpm_key()
    if not key:
        print("No GetSongBPM API key. Get a free one at https://getsongbpm.com/api, "
              "then run: bpmmonster set-key YOUR_KEY", file=sys.stderr)
        return 2

    def progress(row, rec):
        extra = f" → {rec.hit_artist} - {rec.hit_title}: {rec.hit_bpm} BPM, {rec.hit_key}" if rec.hit_title else ""
        print(f"  {rec.status:<9} {row['artist']} - {row['title']}{extra}")

    try:
        rep = lookup_pending(conn, GetSongBPM(key), limit=args.limit, on_result=progress)
    except LookupFailed as exc:
        print(f"Lookup stopped: {exc}. Check your API key with set-key.", file=sys.stderr)
        return 2
    print(f"{rep.matched} matched, {rep.suggested} suggestions, {rep.no_match} not found, {rep.errors} errors")
    print(ATTRIBUTION)
    return 0


def cmd_suggestions(conn, args) -> int:
    rows = L.list_suggestions(conn, Source.GETSONGBPM)
    if not rows:
        print("no suggestions")
        return 0
    for r in rows:
        print(f"{r['track_id']:>4}  {r['artist']} - {r['title']}  →  {r['hit_artist']} - {r['hit_title']}  "
              f"({r['hit_bpm']} BPM, {r['hit_key']}, match {r['match_score']:.2f})")
    print("Accept one with: bpmmonster accept TRACK_ID")
    return 0


def cmd_accept(conn, args) -> int:
    try:
        accept_suggestion(conn, args.track_id)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"track {args.track_id}: online values accepted")
    return 0


COMMANDS = {"scan": cmd_scan, "list": cmd_list, "set": cmd_set, "golden": cmd_golden,
            "set-key": cmd_set_key, "lookup": cmd_lookup, "suggestions": cmd_suggestions, "accept": cmd_accept}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bpmmonster", description="BPM Monster engine (debug CLI)")
    p.add_argument("--db", type=Path, default=None, help="library database file")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="import a folder and analyse new/changed files")
    s.add_argument("folder", type=Path)
    s.add_argument("--workers", type=int, default=None)
    ls = sub.add_parser("list", help="show tracks with resolved values")
    ls.add_argument("--checks", action="store_true", help="only tracks that need checking")
    st = sub.add_parser("set", help="manual override (always wins)")
    st.add_argument("track_id", type=int)
    st.add_argument("field", choices=FIELDS)
    st.add_argument("value")
    g = sub.add_parser("golden", help="accuracy against a CSV of known-correct values")
    g.add_argument("csv", type=Path)
    sk = sub.add_parser("set-key", help="save your GetSongBPM API key")
    sk.add_argument("key")
    lk = sub.add_parser("lookup", help="fetch BPM/key online for tracks not looked up yet")
    lk.add_argument("--limit", type=int, default=None)
    sub.add_parser("suggestions", help="weak online matches waiting for you")
    ac = sub.add_parser("accept", help="accept a suggested online match")
    ac.add_argument("track_id", type=int)
    sub.add_parser("ui", help="open the desktop app")
    args = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # song titles contain characters the Windows console codepage lacks
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if args.cmd == "ui":
        from bpmmonster.ui.app import run
        return run(args.db or default_db_path())

    db_path: Path = args.db or default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_db(db_path)
    conn = connect(db_path)
    try:
        return COMMANDS[args.cmd](conn, args)
    finally:
        conn.close()
