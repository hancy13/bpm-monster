"""Built-in genre → typical BPM range table, used to fix half/double tempo."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Genre:
    name: str
    lo: float
    hi: float
    aliases: tuple[str, ...]


def normalize(text: str) -> str:
    text = text.lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _g(name: str, lo: float, hi: float, *aliases: str) -> Genre:
    return Genre(normalize(name), lo, hi, tuple(normalize(a) for a in (name, *aliases)))


DEFAULT_GENRES: tuple[Genre, ...] = (
    _g("reggaeton", 88, 100, "dembow", "perreo", "urbano latino"),
    _g("dancehall", 90, 110),
    _g("moombahton", 105, 115),
    _g("hip hop", 70, 115, "hiphop", "rap"),
    _g("trap", 130, 150),
    _g("r&b", 60, 130, "rnb", "contemporary r&b"),
    _g("pop", 70, 150),  # broad genres get wide ranges: tempos vary a lot
    _g("k-pop", 100, 140, "kpop"),
    _g("afrobeats", 95, 115, "afrobeat", "afropop"),
    _g("amapiano", 108, 118),
    _g("afro house", 118, 125),
    _g("house", 118, 130),
    _g("deep house", 115, 125),
    _g("tech house", 122, 130),
    _g("progressive house", 124, 130),
    _g("electro house", 125, 130),
    _g("edm", 124, 132, "big room"),
    _g("techno", 125, 145),
    _g("hard techno", 140, 160),
    _g("trance", 130, 140),
    _g("psytrance", 138, 148, "psy trance"),
    _g("drum and bass", 160, 180, "drum n bass", "dnb", "d and b", "jungle"),
    _g("dubstep", 135, 145),
    _g("uk garage", 128, 140, "garage", "2 step"),
    _g("breakbeat", 125, 140, "breaks"),
    _g("hardstyle", 145, 160),
    _g("hardcore", 160, 200, "happy hardcore", "gabber"),
    _g("post-hardcore", 80, 190, "post punk", "emo", "screamo", "math rock"),
    _g("punk", 140, 200, "pop punk"),
    _g("shoegaze", 70, 150, "dream pop"),
    _g("electro", 120, 135),
    _g("disco", 110, 130, "nu disco"),
    _g("funk", 95, 125),
    _g("baile funk", 125, 135, "funk carioca"),
    _g("soul", 70, 110),
    _g("salsa", 150, 210),
    _g("bachata", 120, 140),
    _g("merengue", 120, 160),
    _g("cumbia", 85, 110),
    _g("latin", 90, 130),
    _g("reggae", 60, 95),
    _g("rock", 70, 180),
    _g("post-rock", 60, 160),
    _g("indie", 70, 170, "alternative"),
    _g("metal", 100, 180),
    _g("jazz", 80, 160),
    _g("lo-fi", 70, 95, "lofi", "chillhop"),
    _g("downtempo", 80, 110, "chillout", "trip hop"),
    _g("footwork", 155, 165, "juke"),
    _g("jersey club", 135, 145),
    _g("phonk", 120, 150),
    _g("grime", 138, 142),
)

_ALIAS_INDEX: list[tuple[str, Genre]] = sorted(
    ((alias, g) for g in DEFAULT_GENRES for alias in g.aliases),
    key=lambda pair: len(pair[0]),
    reverse=True,
)


def _find(text: str | None) -> Genre | None:
    if not text:
        return None
    padded = f" {normalize(text)} "
    for alias, genre in _ALIAS_INDEX:
        if f" {alias} " in padded:
            return genre
    return None


def match_genre(genre_text: str | None, path: str | None) -> Genre | None:
    """Match the genre tag first, then any folder name in the path."""
    return _find(genre_text) or _find(path)
