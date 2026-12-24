"""Scan a folder of audio files and read their tags."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import mutagen
import soundfile as sf
from mutagen.easyid3 import EasyID3

AUDIO_EXTS = {".mp3", ".wav", ".flac", ".aiff", ".aif", ".m4a"}
CHUNK = 256 * 1024

EasyID3.RegisterTextKey("initialkey", "TKEY")


@dataclass(frozen=True)
class FileInfo:
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None
    genre: str | None
    tag_bpm: float | None
    tag_key: str | None
    album: str | None = None


def fingerprint(path: str | Path) -> str:
    size = os.path.getsize(path)
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(CHUNK))
        if size > 2 * CHUNK:
            f.seek(-CHUNK, os.SEEK_END)
            h.update(f.read(CHUNK))
    return h.hexdigest()


def _first(tags, *names: str) -> str | None:
    for name in names:
        try:
            v = tags.get(name)
        except Exception:
            v = None
        if v:
            text = str(v[0] if isinstance(v, list) else v).strip()
            if text:
                return text
    return None


def read_file_info(path: str | Path) -> FileInfo:
    p = Path(path)
    artist, title = "", p.stem
    if " - " in p.stem:
        artist, title = (s.strip() for s in p.stem.split(" - ", 1))
    duration: float | None = None
    genre = tag_key = album = None
    tag_bpm: float | None = None
    try:
        mf = mutagen.File(str(p), easy=True)
    except Exception:
        mf = None
    if mf is not None:
        if getattr(mf, "info", None) is not None:
            duration = float(mf.info.length)
        tags = mf.tags if mf.tags is not None else {}
        title = _first(tags, "title") or title
        artist = _first(tags, "artist") or artist
        genre = _first(tags, "genre")
        album = _first(tags, "album")
        tag_key = _first(tags, "initialkey", "key")
        bpm_text = _first(tags, "bpm")
        try:
            tag_bpm = float(bpm_text) if bpm_text else None
        except ValueError:
            tag_bpm = None
        if tag_bpm is not None and tag_bpm <= 0:
            tag_bpm = None
    if duration is None:
        try:
            duration = float(sf.info(str(p)).duration)
        except Exception:
            pass
    return FileInfo(str(p.resolve()), fingerprint(p), title, artist, duration, genre, tag_bpm, tag_key, album)


def scan_folder(root: str | Path) -> tuple[list[FileInfo], list[tuple[str, str]]]:
    """Return (infos, failures) where failures are (path, reason)."""
    return read_files(sorted(Path(root).rglob("*")))


def read_files(paths) -> tuple[list[FileInfo], list[tuple[str, str]]]:
    """Like scan_folder, for the given files; anything that isn't audio is skipped."""
    infos: list[FileInfo] = []
    failures: list[tuple[str, str]] = []
    for p in map(Path, paths):
        if not p.is_file() or p.suffix.lower() not in AUDIO_EXTS:
            continue
        try:
            infos.append(read_file_info(p))
        except Exception as exc:
            failures.append((str(p), f"{type(exc).__name__}: {exc}"))
    return infos, failures
