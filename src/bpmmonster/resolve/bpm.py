# src/bpmmonster/resolve/bpm.py
"""Pick a track's final BPM from all candidates, fixing half/double and supported 2:3 errors."""
from __future__ import annotations

from bpmmonster.model.values import Candidate, Flag, Resolved, Source

AGREE_TOL = 0.02
LIKELY_ZONE = (75.0, 150.0)
POSSIBLE = (40.0, 220.0)  # online and tag values outside this are mistakes (seen: 486)
MULTIPLIERS = (0.5, 1.0, 2.0)
TRIPLET_MULTIPLIERS = (2 / 3, 1.5)  # only when another source supports the result
GENRE_BONUS = 1.0
ZONE_BONUS = 0.3
MULTIPLIED_PENALTY = 0.05
TRIPLET_PENALTY = 0.1
TIE_BREAK = 0.01  # agreeing sources: prefer the more confident one's exact value
LOW_CONFIDENCE = 0.5


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= AGREE_TOL * max(a, b)


def resolve_bpm(cands: list[Candidate], genre_range: tuple[float, float] | None) -> Resolved:
    bpm = [c for c in cands if c.field == "bpm"]
    manual = [c for c in bpm if c.source == Source.MANUAL]
    if manual:
        return Resolved(f"{float(manual[-1].value):.2f}", 1.0, ())
    bpm = [c for c in bpm if POSSIBLE[0] <= float(c.value) <= POSSIBLE[1]]
    if not bpm:
        return Resolved(None, 0.0, (Flag.LOW_CONFIDENCE,))

    vals = [(float(c.value), c) for c in bpm]
    total = sum(c.confidence for _, c in vals)

    def support(v: float, exclude: Candidate | None = None) -> float:
        return sum(c.confidence for raw, c in vals if c is not exclude and _close(raw, v))

    best_v, best_score = vals[0][0], float("-inf")
    for raw, cand in vals:
        options = [(m, 0.0 if m == 1.0 else MULTIPLIED_PENALTY) for m in MULTIPLIERS]
        options += [(m, TRIPLET_PENALTY) for m in TRIPLET_MULTIPLIERS if support(raw * m, exclude=cand) > 0]
        for m, penalty in options:
            v = raw * m
            score = support(v) - penalty + TIE_BREAK * cand.confidence
            if genre_range and genre_range[0] <= v <= genre_range[1]:
                score += GENRE_BONUS
            # Always applied, so a genre match alone can't drag a confident,
            # normal-tempo reading out of range (found on real music: Hum, Janet Jackson).
            if LIKELY_ZONE[0] <= v <= LIKELY_ZONE[1]:
                score += ZONE_BONUS
            if score > best_score:
                best_v, best_score = v, score

    def fits(raw: float) -> bool:
        return any(_close(raw * m, best_v) for m in MULTIPLIERS)

    def fits_triplet(raw: float) -> bool:
        return any(_close(raw * m, best_v) for m in TRIPLET_MULTIPLIERS)

    s = sum(c.confidence for raw, c in vals if fits(raw) or fits_triplet(raw))
    confidence = round(min(1.0, s) * (s / total), 3) if total > 0 else 0.0

    flags: list[str] = []
    analysis = [raw for raw, c in vals if c.source == Source.ANALYSIS]
    if analysis and not any(_close(a, best_v) for a in analysis) and any(fits(a) for a in analysis):
        flags.append(Flag.HALF_DOUBLE)
    if any(not fits(raw) and fits_triplet(raw) for raw, _ in vals):
        flags.append(Flag.TRIPLET)
    if any(not fits(raw) and not fits_triplet(raw) for raw, _ in vals):
        flags.append(Flag.DISAGREEMENT)
    if genre_range and not (genre_range[0] <= best_v <= genre_range[1]):
        flags.append(Flag.OUTSIDE_GENRE)
    if confidence < LOW_CONFIDENCE:
        flags.append(Flag.LOW_CONFIDENCE)
    return Resolved(f"{best_v:.2f}", confidence, tuple(flags))
