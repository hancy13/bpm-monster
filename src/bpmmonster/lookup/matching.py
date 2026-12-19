"""Decide whether an online search hit is the same recording as a library track."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

STRONG = 0.85  # applied automatically
WEAK = 0.60    # kept as a suggestion the user accepts
NO_ARTIST_CAP = 0.80  # without an artist we can't be sure enough to auto-apply
TITLE_PLAUSIBLE = 0.75  # below this, titles must contain one another to be even a suggestion
ARTIST_PLAUSIBLE = 0.5  # below this the artist is someone else: not even a suggestion

_TRACK_NO = re.compile(r"^\d{1,3}\s*[-.]?\s+")
_BRACKETS = re.compile(r"\[[^\]]*\]")
_NOISE_PARENS = re.compile(
    r"\((?:feat|ft|with|original|extended|radio|album|explicit|remaster|\d{4} version|version)[^)]*\)",
    re.IGNORECASE,
)
# " - 2011 Remaster", " - Radio Edit": same recording. Remixes are kept (different track, often different BPM).
_DASH_NOISE = re.compile(r"\s+[-\u2013]\s+(?:\d{4}\s+)?(?:remaster(?:ed)?|radio edit|single version|album version|edit|mono|stereo)\b.*$", re.IGNORECASE)
_FEAT_TAIL = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", re.IGNORECASE)
_ARTIST_SPLIT = re.compile(r"\s*(?:&|,|\bx\b|\band\b|\bfeat\.?|\bft\.?|\bfeaturing\b|\bwith\b)\s*", re.IGNORECASE)


def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def _words(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s.lower()).split())


def normalize_title(title: str) -> str:
    s = _TRACK_NO.sub("", title.strip())
    s = _DASH_NOISE.sub("", s)
    s = _BRACKETS.sub(" ", s)
    s = _NOISE_PARENS.sub(" ", s)
    s = _FEAT_TAIL.sub("", s)
    return _words(_ascii(s))


def normalize_artist(artist: str) -> str:
    if not artist:
        return ""
    primary = _ARTIST_SPLIT.split(artist.strip(), maxsplit=1)[0]
    return _words(_ascii(primary))


def _similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def match_score(title: str, artist: str, hit_title: str, hit_artist: str) -> float:
    nt, nh = normalize_title(title), normalize_title(hit_title)
    t = _similarity(nt, nh)
    if not normalize_artist(artist):
        score = min(t, NO_ARTIST_CAP)
    else:
        a = _similarity(normalize_artist(artist), normalize_artist(hit_artist))
        score = 0.6 * t + 0.4 * a
        if a < ARTIST_PLAUSIBLE:  # same title, different artist (e.g. a song-only search hit)
            score = min(score, WEAK - 0.01)
    # whole-word containment ("rope" must not match inside "property")
    if t < TITLE_PLAUSIBLE and not (nt and nh and (f" {nt} " in f" {nh} " or f" {nh} " in f" {nt} ")):
        score = min(score, WEAK - 0.01)
    return score
