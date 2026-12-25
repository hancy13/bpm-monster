import random
import time

from bpmmonster.harmony.scoring import TrackFacts
from bpmmonster.ordering.search import MixRequest, build_order, path_cost


def f(bpm, key="8A", energy=5.0, ts="4/4"):
    return TrackFacts(bpm, key, energy, frozenset(), None, ts, False, "inherit")


def test_climbs_along_curve():
    pool = {i: f(bpm) for i, bpm in enumerate([128, 100, 116, 92, 140, 108, 124, 132])}
    req = MixRequest(start_bpm=90, end_bpm=140, length=8, shape="linear", budget_s=0.3, seed=1)
    res = build_order(pool, req)
    bpms = [pool[i].bpm for i in res.order]
    assert bpms == sorted(bpms)
    assert len(set(res.order)) == 8


def test_picks_subset_and_respects_locks():
    pool = {i: f(90 + i * 2) for i in range(30)}   # 90..148
    req = MixRequest(start_bpm=100, end_bpm=120, length=6, shape="linear", budget_s=0.3, seed=2,
                     locks={3: 29})                # force the 148 BPM track into slot 3
    res = build_order(pool, req)
    assert len(res.order) == 6 and res.order[3] == 29
    assert len(set(res.order)) == 6
    # before the lock the picks follow the curve; after the 148 BPM lock the backwards-drop
    # penalty (3/BPM) outweighs the curve penalty (2/BPM), so they stay high instead of dropping
    assert all(100 - 4 <= pool[i].bpm <= 120 + 4 for i in res.order[:3])
    assert all(pool[i].bpm >= pool[29].bpm - 8 for i in res.order[4:])


def test_blocked_pairs_avoided():
    pool = {0: f(120), 1: f(121, ts="3/4"), 2: f(122), 3: f(123)}
    res = build_order(pool, MixRequest(120, 123, 3, "linear", budget_s=0.2, seed=3))
    assert 1 not in res.order


def test_notes_when_pool_is_short():
    pool = {0: f(100), 1: f(101)}
    res = build_order(pool, MixRequest(100, 140, 5, "linear", budget_s=0.1, seed=4))
    assert len(res.order) == 2
    assert any("only 2" in n for n in res.notes)


def test_improves_on_greedy_and_is_fast():
    rnd = random.Random(7)
    keys = [f"{n}{l}" for n in range(1, 13) for l in "AB"]
    pool = {i: f(rnd.uniform(88, 150), rnd.choice(keys), rnd.uniform(2, 9)) for i in range(100)}
    req = MixRequest(90, 145, 43, "linear", budget_s=2.0, seed=5)
    t0 = time.perf_counter()
    res = build_order(pool, req)
    elapsed = time.perf_counter() - t0
    assert elapsed < 3.0
    assert len(res.order) == 43 and len(set(res.order)) == 43
    assert res.cost <= res.greedy_cost


def test_best_match_ignores_start_and_end_bpm():
    from bpmmonster.harmony.scoring import TrackFacts
    from bpmmonster.ordering.curve import BEST_MATCH, RISING
    from bpmmonster.ordering.search import MixRequest, build_order
    pool = {i: f(b, energy=None) for i, b in enumerate([120, 121, 122, 123, 124])}
    # a curve from 90 to 170 would be impossible; best match just chains them
    res = build_order(pool, MixRequest(90, 170, 5, BEST_MATCH, budget_s=0.3))
    assert sorted(res.order) == [0, 1, 2, 3, 4]
    assert res.targets == [pool[t].bpm for t in res.order]
    rising = build_order(pool, MixRequest(170, 90, 5, RISING, budget_s=0.3))
    bpms = [pool[t].bpm for t in rising.order]
    assert bpms == sorted(bpms)


def _long_pool():
    rnd = random.Random(11)
    keys = [f"{n}{l}" for n in range(1, 13) for l in "AB"]
    return {i: f(rnd.uniform(80, 170), rnd.choice(keys), None) for i in range(150)}


def test_long_mix_does_not_dump_leftovers_at_the_end():
    from bpmmonster.harmony.scoring import score_pair
    from bpmmonster.ordering.curve import BEST_MATCH
    pool = _long_pool()
    res = build_order(pool, MixRequest(100, 128, 150, BEST_MATCH, budget_s=0.8, seed=1))
    assert sorted(res.order) == sorted(pool)
    diffs = [score_pair(pool[a], pool[b]).bpm_diff for a, b in zip(res.order, res.order[1:])]
    assert max(diffs) < 0.2  # the old search left a 30% jump here; time-limited, so allow some spread
    assert res.cost < res.greedy_cost
    assert not any("off the curve" in n for n in res.notes)


def test_locks_and_cost_hold_in_a_long_mix():
    from bpmmonster.harmony.scoring import Weights
    from bpmmonster.ordering.search import _Ctx
    pool = _long_pool()
    locks = {0: 5, 40: 9, 41: 77, 99: 3}
    for shape in ("linear", "best match (any BPM)"):
        req = MixRequest(90, 160, 100, shape, locks=locks, budget_s=0.2, seed=3)
        res = build_order(pool, req)
        assert len(set(res.order)) == 100
        assert all(res.order[p] == t for p, t in locks.items())
        if shape == "linear":  # the running total matches scoring the result from scratch
            assert abs(res.cost - path_cost(_Ctx(pool, req, Weights(), True), res.order, res.targets)) < 1e-6
