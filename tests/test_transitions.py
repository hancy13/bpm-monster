from bpmmonster.harmony.scoring import TrackFacts
from bpmmonster.ordering.transitions import transitions


def f(bpm, key, ts="4/4"):
    return TrackFacts(bpm, key, 5.0, frozenset(), None, ts, False, "inherit")


def test_transition_info():
    facts = {1: f(120, "8A"), 2: f(126, "8A"), 3: f(126, "9A", ts="3/4")}
    tr = transitions([1, 2, 3], facts, pitch=True)
    assert len(tr) == 2
    t = tr[0]
    assert (t.from_id, t.to_id) == (1, 2)
    assert round(t.stretch_pct, 1) == -4.8          # 126 slowed to 120
    assert t.heard_key == "1A"                      # about -0.84 semitones, so -1 → 8A - 7 = 1A
    assert t.score.blocked is False
    assert "time signature" in " ".join(tr[1].warnings)
