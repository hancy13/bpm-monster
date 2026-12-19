"""Pick a track's final key (Camelot) from all candidates."""
from __future__ import annotations

from collections import defaultdict

from bpmmonster.harmony.camelot import parse_key
from bpmmonster.model.values import Candidate, Flag, Resolved, Source

LOW_CONFIDENCE = 0.5


def resolve_key(cands: list[Candidate]) -> Resolved:
    keys = [c for c in cands if c.field == "key"]
    manual = [c for c in keys if c.source == Source.MANUAL and parse_key(c.value)]
    if manual:
        return Resolved(str(parse_key(manual[-1].value)), 1.0, ())

    groups: dict[str, list[Candidate]] = defaultdict(list)
    for c in keys:
        parsed = parse_key(c.value)
        if parsed:
            groups[str(parsed)].append(c)
    if not groups:
        return Resolved(None, 0.0, (Flag.LOW_CONFIDENCE,))

    total = sum(c.confidence for g in groups.values() for c in g)
    agreed = {k: g for k, g in groups.items() if len({c.source for c in g}) >= 2}
    if agreed:
        best = max(agreed, key=lambda k: sum(c.confidence for c in agreed[k]))
    else:
        best = max(groups, key=lambda k: max(c.confidence for c in groups[k]))

    s = sum(c.confidence for c in groups[best])
    confidence = round(min(1.0, s) * (s / total), 3)
    flags: list[str] = []
    if len(groups) > 1:
        flags.append(Flag.DISAGREEMENT)
    if confidence < LOW_CONFIDENCE:
        flags.append(Flag.LOW_CONFIDENCE)
    return Resolved(best, confidence, tuple(flags))
