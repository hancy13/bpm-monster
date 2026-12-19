"""Camelot wheel keys, key relations, and the key you hear after a tempo stretch."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

_NOTE_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_CAMELOT_RE = re.compile(r"^0?(1[0-2]|[1-9])\s*([ABab])$")
_MUSICAL_RE = re.compile(r"^([A-Ga-g])([#b♯♭]?)\s*(m|min|minor|maj|major)?$")
_SUFFIX_RE = re.compile(r"(?i)\s*(minor|major|min|maj)$")


@dataclass(frozen=True)
class CamelotKey:
    number: int  # 1..12
    letter: str  # "A" = minor, "B" = major

    def __str__(self) -> str:
        return f"{self.number}{self.letter}"

    @property
    def is_minor(self) -> bool:
        return self.letter == "A"


def from_pitch_class(pc: int, minor: bool) -> CamelotKey:
    n = (7 * pc + (5 if minor else 8)) % 12
    return CamelotKey(12 if n == 0 else n, "A" if minor else "B")


def to_pitch_class(key: CamelotKey) -> int:
    c = 5 if key.is_minor else 8
    return (7 * (key.number - c)) % 12


def parse_key(text: str | None) -> CamelotKey | None:
    """Parse '8A', 'Am', 'A minor', 'F#m', 'Bb', ... into a CamelotKey, or None."""
    if not text:
        return None
    s = text.strip()
    m = _CAMELOT_RE.match(s)
    if m:
        return CamelotKey(int(m.group(1)), m.group(2).upper())
    s = _SUFFIX_RE.sub(lambda mm: mm.group(1).lower(), s)
    m = _MUSICAL_RE.match(s)
    if not m:
        return None
    pc = _NOTE_PC[m.group(1).upper()]
    if m.group(2) in ("#", "♯"):
        pc += 1
    elif m.group(2) in ("b", "♭"):
        pc -= 1
    minor = (m.group(3) or "") in ("m", "min", "minor")
    return from_pitch_class(pc % 12, minor)


DETUNE_THRESHOLD = 0.3  # semitones


def relation(a: CamelotKey, b: CamelotKey) -> str:
    """'same' | 'adjacent' | 'relative' | 'boost' | 'clash' for a transition a -> b."""
    if a == b:
        return "same"
    step = (b.number - a.number) % 12
    if a.letter == b.letter:
        if step in (1, 11):
            return "adjacent"
        if step == 2:
            return "boost"
        return "clash"
    return "relative" if step == 0 else "clash"


def shift_semitones(key: CamelotKey, semitones: int) -> CamelotKey:
    return from_pitch_class((to_pitch_class(key) + semitones) % 12, key.is_minor)


@dataclass(frozen=True)
class HeardKey:
    key: CamelotKey
    semitones: float  # exact pitch change
    detuned: bool     # more than DETUNE_THRESHOLD from a whole semitone


def heard_key(key: CamelotKey, track_bpm: float, played_bpm: float,
              pitch_follows_tempo: bool) -> HeardKey:
    if not pitch_follows_tempo or track_bpm == played_bpm:
        return HeardKey(key, 0.0, False)
    st = 12 * math.log2(played_bpm / track_bpm)
    nearest = round(st)
    return HeardKey(shift_semitones(key, nearest), st, abs(st - nearest) > DETUNE_THRESHOLD)
