"""Local BPM estimate. Half/double errors are fixed later by the resolver."""
from __future__ import annotations

import librosa
import numpy as np

MAX_CONF = 0.7
MIN_CONF = 0.2


def estimate_bpm(y: np.ndarray, sr: int) -> tuple[float, float]:
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
    tempo = float(np.atleast_1d(tempo)[0])
    times = librosa.frames_to_time(beats, sr=sr)
    if len(times) < 4:
        if tempo <= 0:
            raise ValueError("no beat found")
        return tempo, MIN_CONF
    intervals = np.diff(times)
    bpm = 60.0 * (len(times) - 1) / float(times[-1] - times[0])
    cv = float(np.std(intervals) / np.mean(intervals))
    conf = float(np.clip(1.0 - 5.0 * cv, MIN_CONF, MAX_CONF))
    return bpm, conf
