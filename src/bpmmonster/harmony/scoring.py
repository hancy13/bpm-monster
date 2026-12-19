"""Pair score A -> B (0-100), spec §7. Pure: no database, no Qt."""
from __future__ import annotations

from dataclasses import dataclass

from bpmmonster.harmony.camelot import heard_key, parse_key, relation

KEY_POINTS = {"same": 100.0, "adjacent": 85.0, "relative": 85.0, "boost": 60.0, "clash": 0.0}
KEY_UNKNOWN = 50.0
BPM_FULL, BPM_ZERO = 0.03, 0.10
NEUTRAL = 50.0


# Energy is still measured but no longer shown or scored: the audio estimate wasn't reliable enough.
ENERGY_ENABLED = False


@dataclass(frozen=True)
class Weights:
    key: float = 40
    bpm: float = 30
    energy: float = 15 if ENERGY_ENABLED else 0
    tags: float = 15


@dataclass(frozen=True)
class TrackFacts:
    bpm: float | None
    key: str | None
    energy: float | None
    tags: frozenset[str]
    genre: str | None
    time_signature: str = "4/4"
    allow_hard_cut: bool = False
    stretch_mode: str = "inherit"   # inherit | pitch | keylock


@dataclass(frozen=True)
class PairScore:
    total: int
    key: float
    bpm: float
    energy: float
    tags: float
    blocked: bool
    key_relation: str | None
    heard_key: str | None
    detuned: bool
    played_bpm: float | None
    bpm_diff: float | None

    def breakdown(self) -> str:
        key = (f"Key {self.key:.0f} ({self.key_relation or 'unknown'}"
               + (f", heard as {self.heard_key}" if self.heard_key else "")
               + (", detuned" if self.detuned else "") + ")")
        bpm = f"BPM {self.bpm:.0f}" + (f" ({self.bpm_diff:.1%} apart)" if self.bpm_diff is not None else "")
        energy = f" · Energy {self.energy:.0f}" if ENERGY_ENABLED else ""
        text = f"{key} · {bpm}{energy} · Tags {self.tags:.0f}"
        return ("Blocked: time signatures differ. " + text) if self.blocked else text


def _best_multiple(a_bpm: float, b_bpm: float) -> tuple[float, float]:
    """B's tempo after the half/double that brings it closest to A, and the % difference."""
    best = min((b_bpm * m for m in (0.5, 1.0, 2.0)), key=lambda v: abs(v - a_bpm))
    return best, abs(best - a_bpm) / a_bpm


def _bpm_points(diff: float) -> float:
    if diff <= BPM_FULL:
        return 100.0
    if diff >= BPM_ZERO:
        return 0.0
    return 100.0 * (BPM_ZERO - diff) / (BPM_ZERO - BPM_FULL)


def _tag_set(f: TrackFacts) -> set[str]:
    s = {t.strip().lower() for t in f.tags if t.strip()}
    if f.genre and f.genre.strip():
        s.add(f.genre.strip().lower())
    return s


def score_pair(a: TrackFacts, b: TrackFacts, weights: Weights = Weights(),
               pitch_follows_tempo: bool = True) -> PairScore:
    blocked = a.time_signature != b.time_signature and not (a.allow_hard_cut or b.allow_hard_cut)

    played = diff = None
    bpm_pts = NEUTRAL
    if a.bpm and b.bpm:
        b_eff, diff = _best_multiple(a.bpm, b.bpm)
        bpm_pts = _bpm_points(diff)
        played = a.bpm * (b.bpm / b_eff)  # B's own tempo scaled to meet A

    ka, kb = parse_key(a.key), parse_key(b.key)
    rel = heard = None
    detuned = False
    key_pts = KEY_UNKNOWN
    if ka and kb:
        pitch = {"pitch": True, "keylock": False}.get(b.stretch_mode, pitch_follows_tempo)
        if played and b.bpm:
            hk = heard_key(kb, b.bpm, played, pitch)
            kb_heard, detuned = hk.key, hk.detuned
        else:
            kb_heard = kb
        heard = str(kb_heard)
        rel = relation(ka, kb_heard)
        key_pts = KEY_POINTS[rel] * (0.5 if detuned else 1.0)

    en_pts = NEUTRAL
    if a.energy is not None and b.energy is not None:
        en_pts = max(0.0, 100.0 - 15.0 * abs(a.energy - b.energy))

    ta, tb = _tag_set(a), _tag_set(b)
    tag_pts = NEUTRAL if not ta and not tb else 100.0 * len(ta & tb) / len(ta | tb)

    w = weights
    wsum = (w.key + w.bpm + w.energy + w.tags) or 1.0
    total = (w.key * key_pts + w.bpm * bpm_pts + w.energy * en_pts + w.tags * tag_pts) / wsum
    return PairScore(round(total), key_pts, bpm_pts, en_pts, tag_pts, blocked, rel, heard, detuned,
                     played, diff)
