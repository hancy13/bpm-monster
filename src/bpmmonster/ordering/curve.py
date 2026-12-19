"""Target BPM per slot along the chosen curve."""
from __future__ import annotations

SHAPES = ("linear", "slow climb", "plateau then rise")
PLATEAU = 0.4  # share of the mix held at the start BPM


def _ease(t: float, shape: str) -> float:
    if shape == "linear":
        return t
    if shape == "slow climb":
        return t * t
    if shape == "plateau then rise":
        return 0.0 if t <= PLATEAU else (t - PLATEAU) / (1 - PLATEAU)
    raise ValueError(f"shape must be one of {SHAPES}")


def targets(start: float, end: float, n: int, shape: str = "linear") -> list[float]:
    if shape not in SHAPES:
        raise ValueError(f"shape must be one of {SHAPES}")
    if n <= 0:
        return []
    if n == 1:
        return [float(start)]
    return [start + (end - start) * _ease(i / (n - 1), shape) for i in range(n)]
