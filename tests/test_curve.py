import pytest

from bpmmonster.ordering.curve import SHAPES, targets


def test_linear():
    assert targets(90, 150, 5, "linear") == pytest.approx([90, 105, 120, 135, 150])


def test_slow_climb_starts_slow():
    t = targets(90, 150, 5, "slow climb")
    assert t[0] == 90 and t[-1] == 150
    assert t[1] - t[0] < t[-1] - t[-2]


def test_plateau_then_rise():
    t = targets(100, 140, 11, "plateau then rise")
    assert t[:4] == pytest.approx([100] * 4)
    assert t[-1] == pytest.approx(140)
    assert all(b >= a for a, b in zip(t, t[1:]))


def test_edge_cases():
    assert targets(120, 130, 1, "linear") == [120]
    assert targets(120, 130, 0, "linear") == []
    with pytest.raises(ValueError):
        targets(120, 130, 4, "zigzag")
    assert set(SHAPES) >= {"linear", "slow climb", "plateau then rise", "best match (any BPM)"}
