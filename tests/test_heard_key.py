import pytest
from bpmmonster.harmony.camelot import parse_key, relation, shift_semitones, heard_key


@pytest.mark.parametrize("a,b,expected", [
    ("8A", "8A", "same"),
    ("8A", "9A", "adjacent"), ("8A", "7A", "adjacent"), ("12A", "1A", "adjacent"), ("1B", "12B", "adjacent"),
    ("8A", "8B", "relative"), ("8B", "8A", "relative"),
    ("8A", "10A", "boost"), ("11B", "1B", "boost"),
    ("8A", "6A", "clash"), ("8A", "9B", "clash"), ("8A", "3A", "clash"),
])
def test_relation(a, b, expected):
    assert relation(parse_key(a), parse_key(b)) == expected


def test_shift_one_semitone_is_plus_seven():
    assert str(shift_semitones(parse_key("8A"), 1)) == "3A"
    assert str(shift_semitones(parse_key("8B"), -1)) == "1B"
    assert str(shift_semitones(parse_key("5A"), 12)) == "5A"


def test_heard_key_pitch_follows_tempo_exact_semitone():
    h = heard_key(parse_key("8A"), 120.0, 120.0 * 2 ** (1 / 12), pitch_follows_tempo=True)
    assert str(h.key) == "3A"
    assert h.semitones == pytest.approx(1.0)
    assert not h.detuned


def test_heard_key_128_from_120_rounds_to_one_semitone():
    h = heard_key(parse_key("8A"), 120.0, 128.0, pitch_follows_tempo=True)
    assert str(h.key) == "3A"
    assert h.semitones == pytest.approx(1.117, abs=0.001)
    assert not h.detuned


def test_heard_key_between_semitones_is_detuned():
    h = heard_key(parse_key("8A"), 120.0, 124.0, pitch_follows_tempo=True)
    assert h.detuned


def test_heard_key_with_key_lock_is_unchanged():
    h = heard_key(parse_key("8A"), 120.0, 128.0, pitch_follows_tempo=False)
    assert str(h.key) == "8A"
    assert h.semitones == 0.0
    assert not h.detuned
