"""Values with provenance: every BPM/key/energy candidate knows its source and confidence."""
from __future__ import annotations

from dataclasses import dataclass

FIELDS = ("bpm", "key", "energy")


class Source:
    MANUAL = "manual"
    ANALYSIS = "analysis"
    FILE_TAG = "file_tag"
    GETSONGBPM = "getsongbpm"
    SPOTIFY = "spotify_meta"


class Flag:
    HALF_DOUBLE = "half_double_applied"
    DISAGREEMENT = "disagreement"
    TRIPLET = "triplet_relation"
    LOW_CONFIDENCE = "low_confidence"
    OUTSIDE_GENRE = "outside_genre"


@dataclass(frozen=True)
class Candidate:
    field: str        # one of FIELDS
    value: str        # bpm/energy as decimal text, key as Camelot text
    source: str       # one of Source.*
    confidence: float # 0..1


@dataclass(frozen=True)
class Resolved:
    value: str | None
    confidence: float
    flags: tuple[str, ...] = ()
