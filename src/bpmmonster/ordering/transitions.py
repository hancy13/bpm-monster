"""Per-transition details for a finished order."""
from __future__ import annotations

from dataclasses import dataclass

from bpmmonster.harmony.scoring import PairScore, TrackFacts, Weights, score_pair


@dataclass(frozen=True)
class Transition:
    from_id: int
    to_id: int
    score: PairScore
    heard_key: str | None
    stretch_pct: float | None   # how much the incoming track is sped up (+) or slowed (−)
    warnings: tuple[str, ...]


def transitions(order: list[int], facts: dict[int, TrackFacts], weights: Weights = Weights(),
                pitch: bool = True) -> list[Transition]:
    out = []
    for a, b in zip(order, order[1:]):
        s = score_pair(facts[a], facts[b], weights, pitch)
        stretch = None
        if s.played_bpm and facts[b].bpm:
            stretch = 100.0 * (s.played_bpm / facts[b].bpm - 1)
        warn = []
        if s.blocked:
            warn.append("different time signature: hard cut")
        if s.key_relation == "clash":
            warn.append("key clash")
        if s.detuned:
            warn.append("detuned after stretching")
        if stretch is not None and abs(stretch) > 8:
            warn.append(f"big stretch ({stretch:+.1f}%)")
        out.append(Transition(a, b, s, s.heard_key, stretch, tuple(warn)))
    return out
