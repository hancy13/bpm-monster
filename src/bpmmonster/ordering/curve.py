"""Target BPM per slot along the chosen curve."""
from __future__ import annotations

CURVE_SHAPES = ("linear", "slow climb", "plateau then rise")
# No start/end BPM: tracks are chained purely by how well each mixes into the next.
BEST_MATCH = "best match (any BPM)"
RISING = "best match, BPM only rising"
FREE_SHAPES = (BEST_MATCH, RISING)
SHAPES = CURVE_SHAPES + FREE_SHAPES
PLATEAU = 0.4  # share of the mix held at the start BPM


def _ease(t: float, shape: str) -> float:
    if shape == "linear":
        return t
    if shape == "slow climb":
        return t * t
    if shape == "plateau then rise":
        return 0.0 if t <= PLATEAU else (t - PLATEAU) / (1 - PLATEAU)
    if shape in FREE_SHAPES:
        return 0.0  # unused: free shapes don't pull towards a target
    raise ValueError(f"shape must be one of {SHAPES}")


def targets(start: float, end: float, n: int, shape: str = "linear") -> list[float]:
    if shape not in SHAPES:
        raise ValueError(f"shape must be one of {SHAPES}")
    if n <= 0:
        return []
    if n == 1:
        return [float(start)]
    return [start + (end - start) * _ease(i / (n - 1), shape) for i in range(n)]
