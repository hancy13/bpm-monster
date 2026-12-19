"""Energy: loudness + brightness + rhythmic busyness, ranked across the library to 1–10."""
from __future__ import annotations

import librosa
import numpy as np


def raw_energy(y: np.ndarray, sr: int) -> float:
    rms = librosa.feature.rms(y=y)[0]
    loud = float(np.clip((20 * np.log10(float(np.mean(rms)) + 1e-9) + 60) / 60, 0, 1))
    centroid = float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr)[0])) / (sr / 2)
    bright = min(centroid * 4, 1.0)
    duration = len(y) / sr
    onsets = librosa.onset.onset_detect(y=y, sr=sr, units="time")
    busy = min(len(onsets) / duration / 8.0, 1.0) if duration > 0 else 0.0
    return 0.5 * loud + 0.25 * bright + 0.25 * busy


def scale_energy(raws: dict[int, float]) -> dict[int, float]:
    """Rank tracks by raw energy and spread them evenly over 1..10."""
    if not raws:
        return {}
    if len(raws) == 1:
        return {k: 5.0 for k in raws}
    order = sorted(raws, key=lambda k: raws[k])
    n = len(order)
    return {k: round(1 + 9 * i / (n - 1), 1) for i, k in enumerate(order)}
