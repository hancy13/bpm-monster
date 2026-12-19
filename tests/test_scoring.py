import pytest

from bpmmonster.harmony.scoring import TrackFacts, Weights, score_pair


def t(bpm=124.0, key="8A", energy=6.0, tags=(), genre=None, ts="4/4", hard_cut=False, stretch="inherit"):
    return TrackFacts(bpm, key, energy, frozenset(tags), genre, ts, hard_cut, stretch)


def test_identical_tracks_score_100():
    s = score_pair(t(tags={"latin"}), t(tags={"latin"}))
    assert s.total == 100 and not s.blocked and s.key_relation == "same"


def test_key_parts():
    assert score_pair(t(key="8A"), t(key="9A")).key == 85
    assert score_pair(t(key="8A"), t(key="8B")).key == 85
    assert score_pair(t(key="8A"), t(key="10A")).key == 60
    assert score_pair(t(key="8A"), t(key="3B")).key == 0
    assert score_pair(t(key=None), t(key="3B")).key == 50


def test_bpm_part_uses_half_double():
    assert score_pair(t(bpm=124), t(bpm=62)).bpm == 100          # ×2 matches
    assert score_pair(t(bpm=100), t(bpm=103)).bpm == 100         # 3% → full
    assert score_pair(t(bpm=100), t(bpm=110)).bpm == 0           # 10% → none
    assert score_pair(t(bpm=100), t(bpm=106.5)).bpm == pytest.approx(50, abs=1)


def test_heard_key_shifts_with_pitch_mode():
    # B at 118.0 played at 125.0 is about +1 semitone: 8A shifts 7 steps to 3A, which clashes with 8A
    a, b = t(bpm=125.0, key="8A"), t(bpm=118.0, key="8A")
    pitch = score_pair(a, b, pitch_follows_tempo=True)
    assert pitch.heard_key == "3A" and pitch.key_relation == "clash"
    lock = score_pair(a, b, pitch_follows_tempo=False)
    assert lock.heard_key == "8A" and lock.key == 100
    # per-track override beats the global setting
    assert score_pair(a, t(bpm=118.0, key="8A", stretch="keylock"), pitch_follows_tempo=True).key == 100


def test_detuned_halves_key():
    # 124 vs 121.5: about 0.35 semitone, which rounds to 0, so the heard key is the same but detuned
    s = score_pair(t(bpm=124.0, key="8A"), t(bpm=121.5, key="8A"), pitch_follows_tempo=True)
    assert s.detuned and s.heard_key == "8A" and s.key == 50


def test_energy_and_tags():
    assert score_pair(t(energy=6), t(energy=8)).energy == 70
    assert score_pair(t(energy=None), t(energy=8)).energy == 50
    assert score_pair(t(tags={"a", "b"}), t(tags={"b", "c"})).tags == pytest.approx(33.3, abs=0.1)
    assert score_pair(t(), t()).tags == 50
    assert score_pair(t(genre="House"), t(genre="house")).tags == 100


def test_three_four_is_blocked_unless_hard_cut():
    assert score_pair(t(ts="4/4"), t(ts="3/4")).blocked
    assert not score_pair(t(ts="4/4"), t(ts="3/4", hard_cut=True)).blocked


def test_weights_normalise_and_breakdown():
    s = score_pair(t(key="8A"), t(key="3B"), weights=Weights(key=1, bpm=1, energy=0, tags=0))
    assert s.total == 50
    assert "Key" in s.breakdown() and "BPM" in s.breakdown()
