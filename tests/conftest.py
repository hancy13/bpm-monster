import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # UI tests run without a display

import numpy as np
import pytest
import soundfile as sf

SR = 22050


def click_track(bpm: float, secs: float = 20.0, sr: int = SR) -> np.ndarray:
    import librosa
    times = np.arange(0, secs, 60.0 / bpm)
    return librosa.clicks(times=times, sr=sr, length=int(sr * secs)).astype(np.float32)


def tone(freqs: list[float], secs: float = 8.0, sr: int = SR, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(sr * secs)) / sr
    y = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
    return (amp * y).astype(np.float32)


@pytest.fixture
def write_wav():
    def _write(path, y, sr=SR):
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(path), y, sr)
        return path
    return _write
