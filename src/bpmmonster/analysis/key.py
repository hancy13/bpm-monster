"""Local key estimate: chroma vs Krumhansl–Kessler key profiles."""
from __future__ import annotations

import librosa
import numpy as np

from bpmmonster.harmony.camelot import CamelotKey, from_pitch_class

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
MAX_CONF = 0.7
MIN_CONF = 0.1


def key_from_chroma(chroma_mean: np.ndarray) -> tuple[CamelotKey, float]:
    """chroma_mean: 12 values, index 0 = C."""
    if float(np.std(chroma_mean)) < 1e-9:
        raise ValueError("no tonal content")
    scores = []
    for pc in range(12):
        for minor, profile in ((False, MAJOR), (True, MINOR)):
            r = float(np.corrcoef(chroma_mean, np.roll(profile, pc))[0, 1])
            scores.append((r, pc, minor))
    scores.sort(key=lambda s: s[0], reverse=True)
    (r1, pc, minor), (r2, _, _) = scores[0], scores[1]
    conf = float(np.clip(max(r1, 0.0) * min(1.0, (r1 - r2) / 0.1), MIN_CONF, MAX_CONF))
    return from_pitch_class(pc, minor), conf


def estimate_key(y: np.ndarray, sr: int) -> tuple[CamelotKey, float]:
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    return key_from_chroma(chroma.mean(axis=1))
