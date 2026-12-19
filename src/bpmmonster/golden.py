# src/bpmmonster/golden.py
"""Compare resolved values against a CSV of known-correct BPM/key values."""
from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from bpmmonster.harmony.camelot import parse_key
from bpmmonster.store import tracks as T

BPM_TOLERANCE = 1.0


@dataclass
class GoldenRow:
    path: str
    title: str
    expected_bpm: float | None
    expected_key: str | None
    got_bpm: str | None
    got_key: str | None
    bpm_ok: bool | None
    key_ok: bool | None


@dataclass
class GoldenReport:
    rows: list[GoldenRow] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)

    @property
    def bpm_total(self) -> int:
        return sum(r.bpm_ok is not None for r in self.rows)

    @property
    def bpm_correct(self) -> int:
        return sum(r.bpm_ok is True for r in self.rows)

    @property
    def key_total(self) -> int:
        return sum(r.key_ok is not None for r in self.rows)

    @property
    def key_correct(self) -> int:
        return sum(r.key_ok is True for r in self.rows)


def golden_report(conn: sqlite3.Connection, csv_path: str | Path) -> GoldenReport:
    csv_path = Path(csv_path)
    rep = GoldenReport()
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for line in csv.DictReader(f):
            p = Path(line["path"])
            if not p.is_absolute():
                p = csv_path.parent / p
            path = str(p.resolve())
            track = T.get_track_by_path(conn, path)
            if track is None:
                rep.not_found.append(path)
                continue
            res = T.get_resolved(conn, track["id"])
            got_bpm = res["bpm"].value if "bpm" in res else None
            got_key = res["key"].value if "key" in res else None
            exp_bpm = float(line["bpm"]) if (line.get("bpm") or "").strip() else None
            exp_key_parsed = parse_key(line.get("key"))
            exp_key = str(exp_key_parsed) if exp_key_parsed else None
            bpm_ok = None if exp_bpm is None else (got_bpm is not None and abs(float(got_bpm) - exp_bpm) <= BPM_TOLERANCE)
            key_ok = None if exp_key is None else (got_key == exp_key)
            rep.rows.append(GoldenRow(path, track["title"], exp_bpm, exp_key, got_bpm, got_key, bpm_ok, key_ok))
    return rep
