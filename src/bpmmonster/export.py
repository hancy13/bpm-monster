"""Set list files for FL Studio (and later Serato): TXT, CSV, M3U."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SetRow:
    position: int
    title: str
    artist: str
    bpm: str | None
    key: str | None
    heard_key: str | None
    stretch_pct: float | None
    notes: str
    path: str | None


def set_list_txt(name: str, rows: list[SetRow]) -> str:
    lines = [name, "=" * len(name), ""]
    for r in rows:
        bits = [f"{r.bpm or '?'} BPM", r.key or "?"]
        if r.heard_key and r.heard_key != r.key:
            bits.append(f"heard {r.heard_key}")
        if r.stretch_pct is not None:
            bits.append(f"{r.stretch_pct:+.1f}%")
        line = f"{r.position}. {r.artist} – {r.title}  ({', '.join(bits)})"
        lines.append(line + (f"  · {r.notes}" if r.notes else ""))
    return "\n".join(lines) + "\n"


def set_list_csv(path: str | Path, rows: list[SetRow]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:  # BOM so Excel reads accents
        w = csv.writer(fh)
        w.writerow(["Position", "Title", "Artist", "BPM", "Key", "Heard key", "Stretch %", "Notes"])
        for r in rows:
            w.writerow([r.position, r.title, r.artist, r.bpm or "", r.key or "", r.heard_key or "",
                        "" if r.stretch_pct is None else f"{r.stretch_pct:.1f}", r.notes])


def m3u(rows: list[SetRow]) -> str:
    out = ["#EXTM3U"]
    for r in rows:
        if r.path:
            out.append(f"#EXTINF:-1,{r.artist} - {r.title}")
            out.append(r.path)
        else:
            out.append(f"# ☁ {r.artist} – {r.title} (no file)")
    return "\n".join(out) + "\n"
