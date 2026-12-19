"""Pick a track's final energy (1–10)."""
from __future__ import annotations

from bpmmonster.model.values import Candidate, Resolved, Source


def resolve_energy(cands: list[Candidate]) -> Resolved:
    energy = [c for c in cands if c.field == "energy"]
    if not energy:
        return Resolved(None, 0.0, ())
    manual = [c for c in energy if c.source == Source.MANUAL]
    best = manual[-1] if manual else max(energy, key=lambda c: c.confidence)
    confidence = 1.0 if manual else best.confidence
    return Resolved(f"{float(best.value):.1f}", confidence, ())
