import numpy as np
import pytest

from conftest import SR, click_track, tone
from bpmmonster.analysis.analyze import analyze_file, analyze_many
from bpmmonster.analysis.energy import raw_energy, scale_energy
from bpmmonster.analysis.key import MINOR, estimate_key, key_from_chroma
from bpmmonster.analysis.tempo import estimate_bpm


@pytest.mark.parametrize("bpm", [96.0, 120.0, 128.0])
def test_estimate_bpm_on_click_track(bpm):
    est, conf = estimate_bpm(click_track(bpm), SR)
    # half/double is the resolver's job; analysis must land on bpm × {½, 1, 2} within 1%
    assert min(abs(est - bpm * m) / (bpm * m) for m in (0.5, 1, 2)) < 0.01
    assert 0.2 <= conf <= 0.7


def test_key_from_profile_is_exact():
    key, conf = key_from_chroma(np.roll(MINOR, 9))  # A minor profile
    assert str(key) == "8A"
    assert 0.3 < conf <= 0.7


def test_key_from_a_minor_triad():
    key, _ = estimate_key(tone([220.0, 261.63, 329.63], secs=6), SR)
    assert str(key) in ("8A", "8B")  # pure triads can read as the relative major


def test_key_rejects_flat_chroma():
    with pytest.raises(ValueError):
        key_from_chroma(np.ones(12))


def test_energy_loud_busy_beats_quiet():
    rng = np.random.default_rng(0)
    quiet = tone([220.0], secs=6, amp=0.02)
    noise = rng.normal(0, 0.5, SR * 6).astype(np.float32)
    env = (np.arange(SR * 6) % (SR // 8) < SR // 32).astype(np.float32)
    loud = noise * env
    assert raw_energy(loud, SR) > raw_energy(quiet, SR)


def test_scale_energy():
    assert scale_energy({}) == {}
    assert scale_energy({7: 0.3}) == {7: 5.0}
    assert scale_energy({1: 0.1, 2: 0.9, 3: 0.5}) == {1: 1.0, 3: 5.5, 2: 10.0}


def test_analyze_file_and_errors(tmp_path, write_wav):
    p = write_wav(tmp_path / "c.wav", click_track(120.0, secs=12))
    r = analyze_file(str(p))
    assert r.error is None and r.bpm is not None and r.key is not None and r.energy_raw is not None

    bad = tmp_path / "broken.wav"
    bad.write_bytes(b"not audio")
    assert analyze_file(str(bad)).error is not None

    results = analyze_many([str(p), str(bad)], workers=1)
    assert [r.error is None for r in results] == [True, False]
