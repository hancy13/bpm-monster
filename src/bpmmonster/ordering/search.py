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
NEAR = 12             # follow-up candidates tried per track
LONG_MIX = 60         # tracks the chosen search time is meant for; longer mixes get more
JUMP_FREE = 0.06      # tempo gaps up to 6% cost nothing extra...
JUMP_COST = 300.0     # ...beyond that, 3 points per % so one huge jump is worse than a few small ones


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
                    # the score bottoms out at 10% apart; without this a 50% jump looks no worse
                    jump = JUMP_COST * max(0.0, (s.bpm_diff or 0.0) - JUMP_FREE)
                    self.score[a, b] = BLOCKED if s.blocked else 100.0 - s.total + jump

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


def budget_for(budget_s: float, n: int) -> float:
    """Long mixes need more search time: the chosen time counts for up to LONG_MIX tracks."""
    return budget_s * max(1.0, n / LONG_MIX)


def _anneal(ctx: _Ctx, start: list[int], tg: list[float], locks: dict[int, int], seed: int,
            budget_s: float) -> tuple[list[int], float]:
    """Improve the order with small moves. Only the slots and transitions a move touches are
    re-scored, so even a long mix gets many tries per second."""
    n = len(start)
    cur, best = list(start), list(start)
    cur_cost = best_cost = path_cost(ctx, cur, tg)
    free = [i for i in range(n) if i not in locks]
    if not free or (n < 2 and len(ctx.ids) < 2):
        return best, best_cost
    edge = {a: {b: ctx.step_cost(a, b) for b in ctx.ids if b != a} for a in ctx.ids}
    slots = ctx.req.w_curve != 0
    follow = {a: sorted(edge[a], key=edge[a].__getitem__)[:NEAR] for a in ctx.ids}
    pos = {t: i for i, t in enumerate(cur)}
    unused = [t for t in ctx.ids if t not in pos]

    def cost(order: list[int], lo: int, hi: int) -> float:
        """Slots lo..hi and every transition touching them."""
        c = sum(ctx.slot_cost(order[i], tg[i]) for i in range(lo, hi + 1)) if slots else 0.0
        run = order[max(0, lo - 1):hi + 2]
        return c + sum(edge[a][b] for a, b in zip(run, run[1:]))

    rnd = random.Random(seed)
    temp0 = max(1.0, best_cost / n * 0.3) if best_cost < BLOCKED else 30.0
    t0 = time.perf_counter()
    temp, tries = temp0, 0
    while True:
        if tries % 64 == 0:
            frac = (time.perf_counter() - t0) / budget_s if budget_s > 0 else 1.0
            if frac >= 1:
                break
            temp = temp0 * (1 - frac) ** 2 + 1e-3
        tries += 1
        kind = rnd.random()
        take = None
        if kind < 0.55 and n >= 3:
            # put a good follower (and maybe the songs after it) right behind some track
            i = rnd.randrange(n)
            t = rnd.choice(follow[cur[i]])
            j = pos.get(t)
            if j is None:
                if i + 1 >= n:
                    continue
                lo = hi = i + 1
                new, take = [t], t
            elif j == i + 1:
                continue
            elif j > i and rnd.random() < 0.4:      # turn the stretch between them around
                lo, hi = i + 1, j
                new = cur[lo:hi + 1][::-1]
            else:
                k = min(n, j + rnd.randint(1, 6))   # move a run of songs there
                if j > i:
                    lo, hi = i + 1, k - 1
                    new = cur[j:k] + cur[lo:j]
                else:
                    k = min(k, i + 1)
                    if k == i + 1:
                        continue
                    lo, hi = j, i
                    new = cur[k:i + 1] + cur[j:k]
        elif kind < 0.75 or not unused:
            i, j = rnd.choice(free), rnd.choice(free)
            if i == j:
                continue
            lo, hi = min(i, j), max(i, j)
            if kind % 0.1 < 0.05:                   # swap two
                new = [cur[hi]] + cur[lo + 1:hi] + [cur[lo]]
            else:                                   # move one
                new = cur[lo + 1:hi + 1] + [cur[lo]] if i < j else [cur[hi]] + cur[lo:hi]
        else:
            lo = hi = rnd.choice(free)
            take = rnd.choice(unused)
            new = [take]
        if any(lo <= q <= hi and new[q - lo] != t for q, t in locks.items()):
            continue
        before = cost(cur, lo, hi)
        old = cur[lo:hi + 1]
        cur[lo:hi + 1] = new
        d = cost(cur, lo, hi) - before
        if d < 0 or rnd.random() < math.exp(-d / temp):
            cur_cost += d
            for q in range(lo, hi + 1):
                pos[cur[q]] = q
            if take is not None:
                unused[unused.index(take)] = old[0]
                del pos[old[0]]
            if cur_cost < best_cost - 1e-9:
                best, best_cost = list(cur), cur_cost
        else:
            cur[lo:hi + 1] = old
    return best, path_cost(ctx, best, tg)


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
    greedy_cost = path_cost(ctx, best, tg)

    best, best_cost = _anneal(ctx, best, tg, locks, req.seed, budget_for(req.budget_s, n))

    off = sum(1 for i, t in enumerate(best) if abs(pool[t].bpm - tg[i]) > 0.05 * tg[i])
    if off and req.shape not in FREE_SHAPES:
        notes.append(f"{off} track{'s' if off != 1 else ''} placed more than 5% off the curve")
    if any(ctx.score[a, b] >= BLOCKED for a, b in zip(best, best[1:])):
        notes.append("some transitions join different time signatures")
    if req.shape in FREE_SHAPES:  # show the BPM path the mix actually takes
        tg = [pool[t].bpm for t in best]
    return MixResult(best, tg, best_cost, greedy_cost, notes)
