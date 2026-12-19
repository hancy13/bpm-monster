"""Apple Music / iTunes library XML (File → Library → Export Library)."""
from __future__ import annotations

import plistlib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname


@dataclass(frozen=True)
class AppleTrack:
    track_id: int
    persistent_id: str
    title: str
    artist: str
    duration: float | None
    genre: str | None
    bpm: float | None
    path: str | None          # local file that exists right now, else None (☁️)
    album: str | None = None


@dataclass(frozen=True)
class ApplePlaylist:
    name: str
    persistent_id: str
    track_ids: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class AppleLibrary:
    tracks: dict[int, AppleTrack]
    playlists: list[ApplePlaylist]


def _local_path(location: str | None) -> str | None:
    if not location or not location.startswith("file:"):
        return None
    u = urlparse(location)
    raw = url2pathname(unquote(u.path))
    if u.netloc and u.netloc != "localhost":      # UNC path on Windows
        raw = f"\\\\{u.netloc}{raw}"
    p = Path(raw)
    return str(p.resolve()) if p.exists() else None


def parse_library(xml_path: str | Path) -> AppleLibrary:
    with open(xml_path, "rb") as fh:
        data = plistlib.load(fh)
    tracks = {}
    for t in data.get("Tracks", {}).values():
        tid = int(t["Track ID"])
        ms = t.get("Total Time")
        tracks[tid] = AppleTrack(
            track_id=tid, persistent_id=str(t.get("Persistent ID", tid)),
            title=t.get("Name", "") or "", artist=t.get("Artist", "") or t.get("Album Artist", "") or "",
            duration=ms / 1000.0 if ms else None, genre=t.get("Genre"),
            bpm=float(t["BPM"]) if t.get("BPM") else None, path=_local_path(t.get("Location")),
            album=t.get("Album") or None)
    playlists = []
    for p in data.get("Playlists", []):
        if p.get("Master") or p.get("Distinguished Kind") or p.get("Folder"):
            continue
        ids = [int(i["Track ID"]) for i in p.get("Playlist Items", []) if int(i["Track ID"]) in tracks]
        playlists.append(ApplePlaylist(p.get("Name", "Playlist"), str(p.get("Playlist Persistent ID", "")), ids))
    return AppleLibrary(tracks, playlists)
