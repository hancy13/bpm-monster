import pytest
from bpmmonster.harmony.camelot import CamelotKey, parse_key, from_pitch_class, to_pitch_class


@pytest.mark.parametrize("text,expected", [
    ("8A", "8A"), ("08a", "8A"), ("12B", "12B"), (" 1a ", "1A"),
    ("Am", "8A"), ("A minor", "8A"), ("A Minor", "8A"), ("Amin", "8A"),
    ("C", "8B"), ("C major", "8B"), ("Cmaj", "8B"),
    ("F#m", "11A"), ("Gbm", "11A"), ("Bbm", "3A"), ("bm", "10A"),
    ("Ab", "4B"), ("E", "12B"), ("Ebm", "2A"), ("Db", "3B"),
])
def test_parse_key(text, expected):
    assert str(parse_key(text)) == expected


@pytest.mark.parametrize("text", [None, "", "H", "13A", "0B", "Xm", "8C", "C##"])
def test_parse_key_rejects_garbage(text):
    assert parse_key(text) is None


def test_round_trip_all_keys():
    for pc in range(12):
        for minor in (True, False):
            key = from_pitch_class(pc, minor)
            assert to_pitch_class(key) == pc
            assert key.is_minor == minor


def test_str_and_equality():
    assert CamelotKey(8, "A") == parse_key("Am")
    assert str(CamelotKey(12, "B")) == "12B"
