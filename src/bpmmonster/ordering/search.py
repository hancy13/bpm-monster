"""Order a mix along a BPM curve: greedy start, then simulated annealing. Pure."""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

from bpmmonster.harmony.scoring import TrackFacts, Weights, score_pair
from bpmmonster.ordering.curve import FREE_SHAPES, RISING, targets

BLOCKED = 1e6
K_OPENERS = 5


@dataclass(frozen=True)
class MixRequest:
    start_bpm: float
    end_bpm: float
    length: int
    shape: str = "linear"
    energy_rising: bool = True
    locks: dict[int, int] = field(default_factory=dict)   # position -> track id
    w_curve: float = 2.0
    w_back: float = 3.0
    back_tolerance: float = 2.0
    w_energy: float = 5.0
    budget_s: float = 2.0
    seed: int = 0


@dataclass(frozen=True)
class MixResult:
    order: list[int]
    targets: list[float]
    cost: float
    greedy_cost: float
    notes: list[str]


class _Ctx:
    def __init__(self, pool: dict[int, TrackFacts], req: MixRequest, weights: Weights, pitch: bool):
        self.ids = list(pool)
        self.facts = pool
        self.req = req
        self.score: dict[tuple[int, int], float] = {}
        for a in self.ids:
            for b in self.ids:
                if a != b:
                    s = score_pair(pool[a], pool[b], weights, pitch)
                    self.score[a, b] = BLOCKED if s.blocked else 100.0 - s.total

    def slot_cost(self, tid: int, target: float) -> float:
        return self.req.w_curve * abs(self.facts[tid].bpm - target)

    def step_cost(self, a: int, b: int) -> float:
        r = self.req
        fa, fb = self.facts[a], self.facts[b]
        c = self.score[a, b] + r.w_back * max(0.0, fa.bpm - fb.bpm - r.back_tolerance)
        if r.energy_rising and fa.energy is not None and fb.energy is not None:
            c += r.w_energy * max(0.0, fa.energy - fb.energy)
        return c


def path_cost(ctx: _Ctx, order: list[int], tg: list[float]) -> float:
    c = sum(ctx.slot_cost(t, tg[i]) for i, t in enumerate(order))
    return c + sum(ctx.step_cost(a, b) for a, b in zip(order, order[1:]))


def _greedy(ctx: _Ctx, tg: list[float], locks: dict[int, int], opener: int | None) -> list[int]:
    n = len(tg)
    locked_ids = set(locks.values())
    used = set(locked_ids)
    order: list[int | None] = [None] * n
    for p, t in locks.items():
        order[p] = t
    if order[0] is None and opener is not None:
        order[0] = opener
        used.add(opener)
    for i in range(n):
        if order[i] is not None:
            continue
        prev = order[i - 1] if i > 0 else None
        nxt = order[i + 1] if i + 1 < n else None
        best, best_c = None, math.inf
        for t in ctx.ids:
            if t in used:
                continue
            c = ctx.slot_cost(t, tg[i])
            if prev is not None:
                c += ctx.step_cost(prev, t)
            if nxt is not None and nxt in locked_ids:
                c += ctx.step_cost(t, nxt)
            if c < best_c:
                best, best_c = t, c
        order[i] = best
        used.add(best)
    return order  # type: ignore[return-value]


def build_order(pool: dict[int, TrackFacts], req: MixRequest, weights: Weights = Weights(),
                pitch: bool = True) -> MixResult:
    notes: list[str] = []
    pool = {i: f for i, f in pool.items() if f.bpm}
    n = min(req.length, len(pool))
    if n < req.length:
        notes.append(f"only {len(pool)} tracks with a BPM in the pool; the mix has {n} instead of {req.length}")
    if n == 0:
        return MixResult([], [], 0.0, 0.0, notes)
    if req.shape in FREE_SHAPES:  # no curve: only the transitions count
        from dataclasses import replace
        req = replace(req, w_curve=0.0, w_back=req.w_back if req.shape == RISING else 0.0)
    tg = targets(req.start_bpm, req.end_bpm, n, req.shape)
    locks = {min(p, n - 1): t for p, t in req.locks.items() if t in pool}
    ctx = _Ctx(pool, req, weights, True if pitch is None else pitch)

    if 0 in locks:
        openers = [None]
    else:
        free = [t for t in ctx.ids if t not in locks.values()]
        openers = sorted(free, key=lambda t: ctx.slot_cost(t, tg[0]))[:K_OPENERS]
    best = min((_greedy(ctx, tg, locks, o) for o in openers), key=lambda o: path_cost(ctx, o, tg))
    greedy_cost = cur_cost = best_cost = path_cost(ctx, best, tg)
    cur = list(best)

    rnd = random.Random(req.seed)
    free_pos = [i for i in range(n) if i not in locks]
    t_end = time.perf_counter() + req.budget_s
    t0 = time.perf_counter()
    temp0 = max(1.0, greedy_cost / max(n, 1) * 0.5)
    if len(free_pos) >= 1:
        while time.perf_counter() < t_end:
            frac = (time.perf_counter() - t0) / req.budget_s
            temp = temp0 * (1 - frac) + 1e-3
            cand = list(cur)
            move = rnd.random()
            unused = [t for t in ctx.ids if t not in set(cur)]
            if move < 0.35 and len(free_pos) >= 2:
                i, j = rnd.sample(free_pos, 2)
                cand[i], cand[j] = cand[j], cand[i]
            elif move < 0.6 and len(free_pos) >= 2:
                i, j = rnd.sample(free_pos, 2)
                t = cand[i]
                seq = [cand[p] for p in free_pos if p != i]
                k = free_pos.index(j) if j in free_pos else 0
                seq.insert(min(k, len(seq)), t)
                for p, v in zip(free_pos, seq):
                    cand[p] = v
            elif move < 0.8 and len(free_pos) >= 3:
                a = rnd.randrange(len(free_pos) - 1)
                b = min(len(free_pos), a + rnd.randint(2, 5))
                run = [cand[free_pos[p]] for p in range(a, b)][::-1]
                for p, v in zip(range(a, b), run):
                    cand[free_pos[p]] = v
            elif unused:
                i = rnd.choice(free_pos)
                cand[i] = rnd.choice(unused)
            else:
                continue
            c = path_cost(ctx, cand, tg)
            if c < cur_cost or rnd.random() < math.exp((cur_cost - c) / temp):
                cur, cur_cost = cand, c
                if c < best_cost:
                    best, best_cost = list(cand), c

    off = sum(1 for i, t in enumerate(best) if abs(pool[t].bpm - tg[i]) > 0.05 * tg[i])
    if off:
        notes.append(f"{off} track{'s' if off != 1 else ''} placed more than 5% off the curve")
    if any(ctx.score[a, b] >= BLOCKED for a, b in zip(best, best[1:])):
        notes.append("some transitions join different time signatures")
    if req.shape in FREE_SHAPES:  # show the BPM path the mix actually takes
        tg = [pool[t].bpm for t in best]
    return MixResult(best, tg, best_cost, greedy_cost, notes)
