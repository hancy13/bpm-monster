# BPM Monster — Milestone 5: Mix ordering — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Commits:** the user commits and pushes when they ask. Don't commit; report a suggested message at each Checkpoint.

**Goal:** On a mix, "Build mix order" picks and orders tracks from a pool along a target BPM curve (start → end, shape, length), respecting locks. Each transition shows its score, heard key, stretch % and warnings, next to a target-vs-actual BPM chart. You can drag to reorder, lock and unlock, regenerate the unlocked part, and export TXT/CSV/M3U for FL Studio.

**Architecture:** a pure `ordering/` package (no DB, no Qt): `curve.py` makes targets, `search.py` does greedy + annealing over a precomputed pair-score matrix, and `transitions.py` builds per-transition info. `store/mixes.py` keeps mix settings and locks. The mix's own track list holds the result. `library.py` connects them: `build_mix`, `mix_transitions`. `export.py` writes the files. The UI adds a Build-mix dialog (run as a background job), mix columns in the table, drag reordering, a curve chart card, and Export.

**Tech Stack:** existing only (the chart is drawn with QPainter).

**Spec refs:** [docs/spec.md](../spec.md) §8.

---

## Decisions (fill gaps in the spec)

- **Pool:** chosen in the dialog. Options: this mix's current tracks (default), any playlist, mix or imported folder, or the whole library. Tracks without a BPM are skipped and counted in the notes.
- **Result:** replaces the mix's track list in order. Pool tracks that weren't picked aren't deleted from anywhere. If the pool was the mix itself, the dialog warns that unpicked tracks drop out of the mix.
- **Playing tempo:** at each transition B is matched to A's tempo (spec §7). **Stretch %** = played/own − 1. **Heard key** follows the global or per-track stretch mode.
- **Curve shapes:** `linear`; `slow climb`, which eases in (t² mapping); `plateau then rise`, which holds the start BPM for the first 40%, then goes linear to the end.
- **Cost weights (defaults):** `w_curve = 2.0` per BPM off target; `w_back = 3.0` per BPM of backwards drop beyond 2 BPM of tolerance; energy drop when rising costs `5 ×` the drop; blocked pairs cost `1e6`.
- **Search budget:** 2 s by default, with a fixed random seed per build so tests are deterministic.
- **Locks:** a lock is (track, position). Locked tracks are always included and never move. If a lock's position is beyond the length, it is clamped to the last slot.

---

## File structure

```
src/bpmmonster/ordering/__init__.py
src/bpmmonster/ordering/curve.py         SHAPES, targets(start, end, n, shape)
src/bpmmonster/ordering/search.py        MixRequest, MixResult, build_order
src/bpmmonster/ordering/transitions.py   Transition, transitions(order, facts, weights, pitch)
src/bpmmonster/store/db.py               (modify) mix_settings, mix_locks tables; user_version 5
src/bpmmonster/store/mixes.py            MixSettings, get/save settings, locks, set_order
src/bpmmonster/store/lists.py            (modify) move_tracks (reorder within a list)
src/bpmmonster/library.py                (modify) build_mix, mix_transitions, MixBuild
src/bpmmonster/export.py                 set_list_txt, set_list_csv, m3u
src/bpmmonster/ui/jobs.py                (modify) mix_job
src/bpmmonster/ui/mix_dialog.py          MixDialog
src/bpmmonster/ui/curve_chart.py         CurveChart, MixCard
src/bpmmonster/ui/track_model.py         (modify) mix overlay: position, lock, transition score, heard key, stretch
src/bpmmonster/ui/main_window.py         (modify) Build mix, export, locks, drag reorder, MixCard in mix views
tests/test_curve.py, test_search.py, test_transitions.py, test_mixes.py, test_export.py,
tests/test_library.py (extend), test_ui_smoke.py (extend)
```

---

### Task 1: Target curve

**Files:** Create `src/bpmmonster/ordering/__init__.py` (empty), `src/bpmmonster/ordering/curve.py`; Test: `tests/test_curve.py`

- [ ] **Step 1: Failing tests**

```python
# tests/test_curve.py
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
    assert set(SHAPES) == {"linear", "slow climb", "plateau then rise"}
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_curve.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/ordering/curve.py
"""Target BPM per slot along the chosen curve."""
from __future__ import annotations

SHAPES = ("linear", "slow climb", "plateau then rise")
PLATEAU = 0.4  # share of the mix held at the start BPM


def _ease(t: float, shape: str) -> float:
    if shape == "linear":
        return t
    if shape == "slow climb":
        return t * t
    if shape == "plateau then rise":
        return 0.0 if t <= PLATEAU else (t - PLATEAU) / (1 - PLATEAU)
    raise ValueError(f"shape must be one of {SHAPES}")


def targets(start: float, end: float, n: int, shape: str = "linear") -> list[float]:
    if shape not in SHAPES:
        raise ValueError(f"shape must be one of {SHAPES}")
    if n <= 0:
        return []
    if n == 1:
        return [float(start)]
    return [start + (end - start) * _ease(i / (n - 1), shape) for i in range(n)]
```

- [ ] **Step 4:** Run it. Expected: PASS.
- [ ] **Step 5: Checkpoint**: `feat(ordering): target BPM curves`

---

### Task 2: Path search

**Files:** Create `src/bpmmonster/ordering/search.py`; Test: `tests/test_search.py`

The cost of an order is the spec's formula. Scores come from a precomputed matrix `S[a][b] = score_pair(...)` (total, blocked), so the search never calls `score_pair` in its loop. The search runs greedy from the locked opener, or from the K = 5 openers closest to the start target, keeping the best. Then it runs annealing moves until the budget runs out: swap two unlocked slots, move one unlocked track, reverse a short unlocked run, or replace a track with an unused pool track.

- [ ] **Step 1: Failing tests**

```python
# tests/test_search.py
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
    assert all(100 - 4 <= pool[i].bpm <= 120 + 4 for j, i in enumerate(res.order) if j != 3)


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
    assert time.perf_counter() - t0 < 3.0
    assert len(res.order) == 43 and len(set(res.order)) == 43
    assert res.cost <= res.greedy_cost
```

- [ ] **Step 2:** Run it. Expected: FAIL.

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/ordering/search.py
"""Order a mix along a BPM curve: greedy start, then simulated annealing. Pure."""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

from bpmmonster.harmony.scoring import TrackFacts, Weights, score_pair
from bpmmonster.ordering.curve import targets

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
    return MixResult(best, tg, best_cost, greedy_cost, notes)
```

- [ ] **Step 4:** Run `tests/test_search.py`. Expected: PASS. If the speed test fails, the matrix build is the hot spot (100 × 99 ≈ 10k `score_pair` calls). Profile it, and cache `parse_key` results inside `score_pair` with `functools.lru_cache` on a helper.
- [ ] **Step 5: Checkpoint**: `feat(ordering): greedy + annealing mix path search`

---

### Task 3: Transitions

**Files:** Create `src/bpmmonster/ordering/transitions.py`; Test: `tests/test_transitions.py`

- [ ] **Step 1: Failing test**

```python
# tests/test_transitions.py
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
```

- [ ] **Step 2:** Run it. Expected: FAIL.

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/ordering/transitions.py
"""Per-transition details for a finished order."""
from __future__ import annotations

from dataclasses import dataclass

from bpmmonster.harmony.scoring import PairScore, TrackFacts, Weights, score_pair


@dataclass(frozen=True)
class Transition:
    from_id: int
    to_id: int
    score: PairScore
    heard_key: str | None
    stretch_pct: float | None   # how much the incoming track is sped up (+) or slowed (−)
    warnings: tuple[str, ...]


def transitions(order: list[int], facts: dict[int, TrackFacts], weights: Weights = Weights(),
                pitch: bool = True) -> list[Transition]:
    out = []
    for a, b in zip(order, order[1:]):
        s = score_pair(facts[a], facts[b], weights, pitch)
        stretch = None
        if s.played_bpm and facts[b].bpm:
            stretch = 100.0 * (s.played_bpm / facts[b].bpm - 1)
        warn = []
        if s.blocked:
            warn.append("different time signature: hard cut")
        if s.key_relation == "clash":
            warn.append("key clash")
        if s.detuned:
            warn.append("detuned after stretching")
        if stretch is not None and abs(stretch) > 8:
            warn.append(f"big stretch ({stretch:+.1f}%)")
        out.append(Transition(a, b, s, s.heard_key, stretch, tuple(warn)))
    return out
```

- [ ] **Step 4:** Run it. Expected: PASS.
- [ ] **Step 5: Checkpoint**: `feat(ordering): transition details`

---

### Task 4: Mix settings, locks and reordering in the store

**Files:** Modify `src/bpmmonster/store/db.py`, `src/bpmmonster/store/lists.py`; Create `src/bpmmonster/store/mixes.py`; Test: `tests/test_mixes.py`

- [ ] **Step 1: Failing tests**

```python
# tests/test_mixes.py
from dataclasses import dataclass

from bpmmonster.store import lists as LS
from bpmmonster.store import mixes as M
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect


@dataclass
class Info:
    path: str
    file_hash: str
    title: str = "t"
    artist: str = "a"
    duration: float | None = None
    genre: str | None = None


def setup(tmp_path):
    c = connect(tmp_path / "lib.sqlite")
    ids = [T.upsert_file_track(c, Info(str(tmp_path / f"{i}.wav"), f"h{i}"))[0] for i in range(4)]
    c.commit()
    mix = LS.create_list(c, "Friday", "mix")
    return c, ids, mix


def test_settings_roundtrip(tmp_path):
    c, ids, mix = setup(tmp_path)
    s = M.get_settings(c, mix)
    assert s == M.MixSettings()          # defaults
    M.save_settings(c, mix, M.MixSettings(start_bpm=95, end_bpm=130, length=20, shape="slow climb",
                                          energy_rising=False, pool="list:7"))
    assert M.get_settings(c, mix).shape == "slow climb"


def test_locks_and_order(tmp_path):
    c, ids, mix = setup(tmp_path)
    M.set_order(c, mix, [ids[2], ids[0], ids[1]])
    assert LS.list_track_ids(c, mix) == [ids[2], ids[0], ids[1]]
    M.set_lock(c, mix, ids[0], True)
    assert M.locks(c, mix) == {1: ids[0]}          # position comes from the current order
    LS.move_tracks(c, mix, [ids[1]], 0)              # drag the last track to the top
    assert LS.list_track_ids(c, mix) == [ids[1], ids[2], ids[0]]
    assert M.locks(c, mix) == {2: ids[0]}
    M.set_lock(c, mix, ids[0], False)
    assert M.locks(c, mix) == {}
```

- [ ] **Step 2:** Run it. Expected: FAIL.

- [ ] **Step 3: Implement.** In `db.py`, before `PRAGMA user_version`, add the tables and bump the version to 5:

```sql
CREATE TABLE IF NOT EXISTS mix_settings (
  list_id INTEGER PRIMARY KEY REFERENCES lists(id) ON DELETE CASCADE,
  data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mix_locks (
  list_id INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  PRIMARY KEY (list_id, track_id)
);
PRAGMA user_version = 5;
```

A lock is stored per track. Its position is wherever the track currently sits in the mix, so dragging a locked track moves its lock with it.

```python
# src/bpmmonster/store/mixes.py
"""Mix settings and locks. The order itself is the mix's list_tracks."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict, dataclass

from bpmmonster.store import lists as LS


@dataclass(frozen=True)
class MixSettings:
    start_bpm: float = 100.0
    end_bpm: float = 128.0
    length: int = 20
    shape: str = "linear"
    energy_rising: bool = True
    pool: str = "self"          # self | all | list:<id> | source:<id>


def get_settings(conn: sqlite3.Connection, list_id: int) -> MixSettings:
    row = conn.execute("SELECT data FROM mix_settings WHERE list_id = ?", (list_id,)).fetchone()
    if not row:
        return MixSettings()
    data = json.loads(row[0])
    known = MixSettings.__dataclass_fields__
    return MixSettings(**{k: v for k, v in data.items() if k in known})


def save_settings(conn: sqlite3.Connection, list_id: int, s: MixSettings) -> None:
    with conn:
        conn.execute("INSERT OR REPLACE INTO mix_settings (list_id, data) VALUES (?, ?)",
                     (list_id, json.dumps(asdict(s))))


def set_order(conn: sqlite3.Connection, list_id: int, track_ids: list[int]) -> None:
    with conn:
        conn.execute("DELETE FROM list_tracks WHERE list_id = ?", (list_id,))
        conn.executemany("INSERT INTO list_tracks (list_id, track_id, position) VALUES (?, ?, ?)",
                         [(list_id, t, i) for i, t in enumerate(track_ids)])
        conn.execute("DELETE FROM mix_locks WHERE list_id = ? AND track_id NOT IN "
                     "(SELECT track_id FROM list_tracks WHERE list_id = ?)", (list_id, list_id))


def set_lock(conn: sqlite3.Connection, list_id: int, track_id: int, locked: bool) -> None:
    with conn:
        if locked:
            conn.execute("INSERT OR IGNORE INTO mix_locks (list_id, track_id) VALUES (?, ?)", (list_id, track_id))
        else:
            conn.execute("DELETE FROM mix_locks WHERE list_id = ? AND track_id = ?", (list_id, track_id))


def locks(conn: sqlite3.Connection, list_id: int) -> dict[int, int]:
    locked = {r[0] for r in conn.execute("SELECT track_id FROM mix_locks WHERE list_id = ?", (list_id,))}
    return {i: t for i, t in enumerate(LS.list_track_ids(conn, list_id)) if t in locked}
```

Append to `lists.py`:

```python
def move_tracks(conn: sqlite3.Connection, list_id: int, track_ids: list[int], to_index: int) -> None:
    """Move tracks (keeping their relative order) so the first lands at to_index."""
    current = list_track_ids(conn, list_id)
    moving = [t for t in current if t in set(track_ids)]
    rest = [t for t in current if t not in set(track_ids)]
    before = sum(1 for t in current[:to_index] if t not in set(track_ids))
    new = rest[:before] + moving + rest[before:]
    with conn:
        conn.executemany("UPDATE list_tracks SET position = ? WHERE list_id = ? AND track_id = ?",
                         [(i, list_id, t) for i, t in enumerate(new)])
```

- [ ] **Step 4:** Run `tests/test_mixes.py` and `tests/test_lists.py`. Expected: PASS.
- [ ] **Step 5: Checkpoint**: `feat(store): mix settings, locks and reordering`

---

### Task 5: Library: build a mix, read its transitions

**Files:** Modify `src/bpmmonster/library.py`; Test: append to `tests/test_library.py`

- [ ] **Step 1: Failing test**

```python
def test_build_mix_and_transitions(tmp_path):
    from bpmmonster.store import lists as LS
    from bpmmonster.store import mixes as M
    c = connect(tmp_path / "m.sqlite")
    ids = []
    for i, bpm in enumerate((126, 100, 118, 110, 135, 150)):
        tid, _ = T.upsert_file_track(c, Info(str(tmp_path / f"{i}.wav"), f"m{i}", f"T{bpm}", "X"))
        T.set_candidate(c, tid, Candidate("bpm", str(bpm), Source.MANUAL, 1.0))
        T.set_candidate(c, tid, Candidate("key", "8A", Source.MANUAL, 1.0))
        resolve_track(c, tid)
        ids.append(tid)
    pool = LS.create_list(c, "Pool", "playlist")
    LS.add_tracks(c, pool, ids)
    mix = LS.create_list(c, "Friday", "mix")
    settings = M.MixSettings(start_bpm=100, end_bpm=135, length=5, pool=f"list:{pool}")
    build = lib.build_mix(c, mix, settings, budget_s=0.2, seed=1)
    titles = [lib.track_detail(c, t).row.title for t in LS.list_track_ids(c, mix)]
    assert titles == ["T100", "T110", "T118", "T126", "T135"]
    assert build.notes == [] or all("off the curve" not in n for n in build.notes)
    tr = lib.mix_transitions(c, mix, pitch=True)
    assert len(tr) == 4 and all(t.score.total > 0 for t in tr)
    assert M.get_settings(c, mix).pool == f"list:{pool}"
```

- [ ] **Step 2:** Run it. Expected: FAIL.

- [ ] **Step 3: Implement** (append to `library.py`):

```python
@dataclass(frozen=True)
class MixBuild:
    order: list[int]
    targets: list[float]
    notes: list[str]
    skipped_no_bpm: int


def pool_track_ids(conn: sqlite3.Connection, list_id: int, pool: str) -> list[int]:
    from bpmmonster.store import lists as LS
    if pool == "self":
        return LS.list_track_ids(conn, list_id)
    if pool == "all":
        return [r["id"] for r in T.list_tracks(conn)]
    kind, _, ident = pool.partition(":")
    if kind == "list":
        return LS.list_track_ids(conn, int(ident))
    if kind == "source":
        return LS.source_track_ids(conn, int(ident))
    raise ValueError(f"unknown pool {pool!r}")


def _facts_for(conn: sqlite3.Connection, ids: list[int]) -> dict:
    out = {}
    for tid in ids:
        r = T.get_track(conn, tid)
        if r is not None:
            out[tid] = facts(_row(conn, r), r["stretch_mode"])
    return out


def build_mix(conn: sqlite3.Connection, list_id: int, s, budget_s: float = 2.0, seed: int = 0,
              weights=None, pitch: bool | None = None) -> MixBuild:
    """Order tracks from the pool along the curve and save the result as the mix's track list."""
    from bpmmonster import settings as S
    from bpmmonster.ordering.search import MixRequest, build_order
    from bpmmonster.store import mixes as M
    weights = weights or S.weights()
    pitch = (S.stretch_mode() == "pitch") if pitch is None else pitch
    M.save_settings(conn, list_id, s)
    locks = M.locks(conn, list_id)
    ids = list(dict.fromkeys(pool_track_ids(conn, list_id, s.pool) + list(locks.values())))
    pool = _facts_for(conn, ids)
    skipped = sum(1 for f in pool.values() if not f.bpm)
    req = MixRequest(s.start_bpm, s.end_bpm, s.length, s.shape, s.energy_rising, locks,
                     budget_s=budget_s, seed=seed)
    res = build_order(pool, req, weights, pitch)
    M.set_order(conn, list_id, res.order)
    for t in locks.values():  # set_order keeps locks only for tracks still in the mix
        M.set_lock(conn, list_id, t, True)
    notes = list(res.notes) + ([f"{skipped} pool tracks have no BPM and were skipped"] if skipped else [])
    return MixBuild(res.order, res.targets, notes, skipped)


def mix_transitions(conn: sqlite3.Connection, list_id: int, weights=None, pitch: bool | None = None):
    from bpmmonster import settings as S
    from bpmmonster.ordering.transitions import transitions
    from bpmmonster.store import lists as LS
    weights = weights or S.weights()
    pitch = (S.stretch_mode() == "pitch") if pitch is None else pitch
    order = [t for t in LS.list_track_ids(conn, list_id)]
    facts_ = _facts_for(conn, order)
    order = [t for t in order if facts_.get(t) and facts_[t].bpm]
    return transitions(order, facts_, weights, pitch)
```

- [ ] **Step 4:** Run `.venv/Scripts/python.exe -m pytest -q`. Expected: all PASS.
- [ ] **Step 5: Checkpoint**: `feat: build mixes from a pool and read transitions`

---

### Task 6: Export

**Files:** Create `src/bpmmonster/export.py`; Test: `tests/test_export.py`

Columns: position, title, artist, BPM, key, heard key, stretch %, notes (warnings + the transition score into this track). M3U lists file paths for tracks with audio, and `# ☁ Artist – Title (no file)` comments for the rest.

- [ ] **Step 1: Failing test**

```python
# tests/test_export.py
import csv

from bpmmonster.export import SetRow, m3u, set_list_csv, set_list_txt


ROWS = [SetRow(1, "One", "A", "120", "8A", "8A", None, "", "C:/m/one.mp3"),
        SetRow(2, "Two", "B", "126", "8A", "1A", -4.8, "score 62 · key clash", None)]


def test_txt_and_csv(tmp_path):
    txt = set_list_txt("Friday", ROWS)
    assert "Friday" in txt and "2. B – Two" in txt and "-4.8%" in txt
    p = tmp_path / "s.csv"
    set_list_csv(p, ROWS)
    rows = list(csv.reader(p.open(encoding="utf-8-sig")))
    assert rows[0][:4] == ["Position", "Title", "Artist", "BPM"]
    assert rows[2][6] == "-4.8"


def test_m3u():
    text = m3u(ROWS)
    assert text.startswith("#EXTM3U")
    assert "C:/m/one.mp3" in text
    assert "# ☁ B – Two (no file)" in text
```

- [ ] **Step 2:** Run it. Expected: FAIL.

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/export.py
"""Set list files for FL Studio (and later Serato): TXT, CSV, M3U."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SetRow:
    position: int
    title: str
    artist: str
    bpm: str | None
    key: str | None
    heard_key: str | None
    stretch_pct: float | None
    notes: str
    path: str | None


def set_list_txt(name: str, rows: list[SetRow]) -> str:
    lines = [name, "=" * len(name), ""]
    for r in rows:
        bits = [f"{r.bpm or '?'} BPM", r.key or "?"]
        if r.heard_key and r.heard_key != r.key:
            bits.append(f"heard {r.heard_key}")
        if r.stretch_pct is not None:
            bits.append(f"{r.stretch_pct:+.1f}%")
        line = f"{r.position}. {r.artist} – {r.title}  ({', '.join(bits)})"
        lines.append(line + (f"  · {r.notes}" if r.notes else ""))
    return "\n".join(lines) + "\n"


def set_list_csv(path: str | Path, rows: list[SetRow]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:  # BOM so Excel reads accents
        w = csv.writer(fh)
        w.writerow(["Position", "Title", "Artist", "BPM", "Key", "Heard key", "Stretch %", "Notes"])
        for r in rows:
            w.writerow([r.position, r.title, r.artist, r.bpm or "", r.key or "", r.heard_key or "",
                        "" if r.stretch_pct is None else f"{r.stretch_pct:.1f}", r.notes])


def m3u(rows: list[SetRow]) -> str:
    out = ["#EXTM3U"]
    for r in rows:
        if r.path:
            out.append(f"#EXTINF:-1,{r.artist} - {r.title}")
            out.append(r.path)
        else:
            out.append(f"# ☁ {r.artist} – {r.title} (no file)")
    return "\n".join(out) + "\n"
```

Add to `library.py` a helper that builds rows from a mix:

```python
def set_rows(conn: sqlite3.Connection, list_id: int):
    from bpmmonster.export import SetRow
    from bpmmonster.store import lists as LS
    order = LS.list_track_ids(conn, list_id)
    trans = {t.to_id: t for t in mix_transitions(conn, list_id)}
    rows = []
    for i, tid in enumerate(order, start=1):
        r = T.get_track(conn, tid)
        row = _row(conn, r)
        t = trans.get(tid)
        notes = "" if t is None else " · ".join((f"score {t.score.total}",) + t.warnings)
        rows.append(SetRow(i, row.title, row.artist, _fmt(row.bpm) if row.bpm else None, row.key,
                           t.heard_key if t else row.key, t.stretch_pct if t else None, notes, r["path"]))
    return rows
```

- [ ] **Step 4:** Run `tests/test_export.py`. Expected: PASS.
- [ ] **Step 5: Checkpoint**: `feat: export set lists as TXT, CSV and M3U`

---

### Task 7: UI: build dialog, mix view, chart, locks, drag reorder, export

**Files:** Create `src/bpmmonster/ui/mix_dialog.py`, `src/bpmmonster/ui/curve_chart.py`; Modify `src/bpmmonster/ui/jobs.py`, `track_model.py`, `main_window.py`, `theme.py`; Test: append to `tests/test_ui_smoke.py`

Behaviour:
- **Build mix order** (toolbar) is enabled only when a mix is selected. Otherwise it explains "Select or create a mix first". It opens `MixDialog`, prefilled from `M.get_settings`:
  - Pool combo: "This mix's tracks" / "Whole library" / each playlist, mix (not itself) and imported folder.
  - Start BPM and end BPM spin boxes (60–200), number of tracks (2–200), shape combo (`SHAPES`), and an "Energy rising" checkbox.
  - Search time (1–10 s, default 2).
  - If the pool is "This mix's tracks" and the length is below the mix's count, a warning line shows: "N tracks will drop out of this mix".
- On OK, run `mix_job(list_id, settings, budget)` through `JobRunner`. The job calls `lib.build_mix` on the worker's connection and returns a summary with its notes. On finish, refresh, and show the notes in the status bar and in the mix card.
- **Mix view** (the current view is a list of kind `mix`):
  - The table shows a `#` position column first and keeps the playlist order (sorting disabled).
  - Locked rows show 🔒 in the badge column.
  - **Heard key** shows the transition's heard key into that track. **Check** shows a score pill for the transition into the track (green ≥ 85, blue ≥ 70, amber below, red on a clash, "3/4" when blocked), plus the warning pills.
  - Implement this as a model overlay: `TrackTableModel.set_mix_info({track_id: (position, locked, Transition | None)})`. When it's set, the model shows the extra column and uses the overlay for Heard key and Check.
- **MixCard** replaces "Best next tracks" in mix views (use a `QStackedWidget` for that card slot):
  - A `CurveChart` paints the target line (dashed) and the actual BPM points joined by a line, with an axis from the min to max BPM.
  - It shows the notes from the last build.
  - Buttons: **Regenerate unlocked** (same settings, new seed), **Export…** (menu with Set list TXT, CSV, M3U playlist; `QFileDialog.getSaveFileName` defaults to `<mix name>.txt/.csv/.m3u` in Documents).
- **Locks:** right-clicking in a mix view adds **Lock position** / **Unlock**, which calls `M.set_lock`, then refresh.
- **Drag reorder:** in mix and playlist views, the table accepts drops of `TRACKS_MIME` from itself. On drop, compute the target row (proxy → source index) and call `LS.move_tracks(list_id, ids, row)`, then refresh. Do this in a small `TrackTable(QTableView)` subclass that emits `reorder(ids, row)`. Set `setDragDropMode(DragDrop)` and `setDefaultDropAction(Qt.MoveAction)` when the view is a list, and `DragOnly` otherwise.

- [ ] **Step 1: Failing smoke test**

```python
def test_build_mix_from_ui(tmp_path, qtbot, monkeypatch):
    from bpmmonster.store import lists as LS
    from bpmmonster.store import mixes as M
    from bpmmonster.model.values import Candidate, Source
    from bpmmonster.pipeline import resolve_track
    from bpmmonster.store import tracks as T
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    mix = win.sidebar.create("mix", name="Friday")
    win.sidebar.add_tracks_to(mix, [r.id for r in lib.track_rows(win.conn)])
    s = M.MixSettings(start_bpm=90, end_bpm=125, length=2, pool="self")
    win.run_mix_build(mix, s, budget_s=0.2, wait=True)   # synchronous for tests
    assert len(LS.list_track_ids(win.conn, mix)) == 2
    assert win.card_stack.currentWidget() is win.mix_card
    assert win.model.columnCount() == len(win.model.columns())   # '#' column present in mix view
    first = LS.list_track_ids(win.conn, mix)[0]
    M.set_lock(win.conn, mix, first, True)
    win.refresh()
    assert M.locks(win.conn, mix) == {0: first}
    rows = lib.set_rows(win.conn, mix)
    assert rows[0].position == 1 and len(rows) == 2
    win.close()
```

`run_mix_build(list_id, settings, budget_s, wait=False)` starts the job. With `wait=True` it runs `mix_job(...)` directly on `self.conn` and calls `_job_done`, so the test needs no thread. `TrackTableModel.columns()` returns the active column tuple: `COLUMNS`, or `("#",) + COLUMNS` in mix mode.

- [ ] **Step 2:** Run it. Expected: FAIL.

- [ ] **Step 3: Implement `jobs.mix_job`**

```python
def mix_job(list_id: int, s, budget_s: float = 2.0, seed: int = 0) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        from bpmmonster import library as lib
        progress("Building mix order…")
        b = lib.build_mix(conn, list_id, s, budget_s=budget_s, seed=seed)
        return f"Mix built: {len(b.order)} tracks" + (" · " + " · ".join(b.notes) if b.notes else "")
    return run
```

- [ ] **Step 4: Implement `curve_chart.py`**

```python
# src/bpmmonster/ui/curve_chart.py
"""BPM curve: target (dashed) vs actual, plus the mix card around it."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget

from bpmmonster.ui import theme


class CurveChart(QWidget):
    def __init__(self):
        super().__init__()
        self.target: list[float] = []
        self.actual: list[float] = []
        self.setMinimumHeight(120)

    def set_data(self, target: list[float], actual: list[float]) -> None:
        self.target, self.actual = target, actual
        self.update()

    def paintEvent(self, _):
        p = theme.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(34, 8, -8, -18)
        vals = [v for v in self.target + self.actual if v]
        if len(self.actual) < 2 or not vals:
            qp.setPen(QColor(p.muted))
            qp.drawText(self.rect(), Qt.AlignCenter, "Build the mix to see its BPM curve")
            return
        lo, hi = min(vals) - 3, max(vals) + 3
        n = max(len(self.target), len(self.actual))

        def pt(i, v):
            x = r.left() + (r.width() * i / (n - 1) if n > 1 else 0)
            return QPointF(x, r.bottom() - (v - lo) / (hi - lo) * r.height())

        qp.setPen(QColor(p.muted))
        for v in (lo + 3, hi - 3):
            y = pt(0, v).y()
            qp.drawText(QRectF(0, y - 8, 30, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v:.0f}")
        if self.target:
            pen = QPen(QColor(p.muted), 1.5, Qt.DashLine)
            qp.setPen(pen)
            for i in range(len(self.target) - 1):
                qp.drawLine(pt(i, self.target[i]), pt(i + 1, self.target[i + 1]))
        accent = QColor(p.accent)
        qp.setPen(QPen(accent, 2))
        pts = [pt(i, v) for i, v in enumerate(self.actual)]
        for a, b in zip(pts, pts[1:]):
            qp.drawLine(a, b)
        qp.setBrush(accent)
        for q in pts:
            qp.drawEllipse(q, 2.5, 2.5)
        qp.setPen(QColor(p.muted))
        qp.drawText(QRectF(r.left(), r.bottom() + 2, r.width(), 16), Qt.AlignLeft, "1")
        qp.drawText(QRectF(r.left(), r.bottom() + 2, r.width(), 16), Qt.AlignRight, str(n))


class MixCard(QFrame):
    regenerate = Signal()
    export = Signal(str)   # "txt" | "csv" | "m3u"

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        title = QLabel("BPM curve")
        title.setObjectName("title")
        self.chart = CurveChart()
        self.notes = QLabel("")
        self.notes.setObjectName("muted")
        self.notes.setWordWrap(True)
        regen = QPushButton("↻  Regenerate unlocked")
        regen.clicked.connect(self.regenerate)
        exp = QToolButton()
        exp.setText("Export…")
        exp.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(exp)
        m.addAction("Set list (TXT)", lambda: self.export.emit("txt"))
        m.addAction("Set list (CSV)", lambda: self.export.emit("csv"))
        m.addAction("Playlist (M3U)", lambda: self.export.emit("m3u"))
        exp.setMenu(m)
        exp.setObjectName("more")
        btns = QHBoxLayout()
        btns.addWidget(regen)
        btns.addWidget(exp)
        btns.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.addWidget(title)
        lay.addWidget(self.chart, 1)
        lay.addWidget(self.notes)
        lay.addLayout(btns)
```

- [ ] **Step 5: Implement `mix_dialog.py`** with the fields listed above. It exposes `settings() -> MixSettings` and `budget() -> float`, and is built from `(conn, list_id, current: MixSettings, mix_count: int)`. Pool combo items carry the pool string as item data (`"self"`, `"all"`, `"list:<id>"`, `"source:<id>"`). Show the "N tracks will drop out" warning label live as the length or pool changes. OK and Cancel go through `QDialogButtonBox`.

- [ ] **Step 6: Wire `main_window.py` and `track_model.py`** as described in Behaviour:
  - `self.card_stack` holds `next_card` and `mix_card`.
  - `_view_changed` switches the stack, toggles the model's mix mode, disables sorting in list views, and sets the drag mode.
  - `refresh()` fills the mix overlay from `lib.mix_transitions` and `M.locks`, and updates `mix_card.chart` with `targets(...)` from the saved settings and the actual BPMs.
  - `run_mix_build`, the regenerate handler (seed = `int(time.time())`), and the export handler (writes with `lib.set_rows` and `export`).
  - `act_build` opens the dialog.
  - Lock/Unlock in the table context menu.
  - The `TrackTable` subclass for drop reordering.
  - Add `QLabel#pill_danger`-style pills for transition scores using the existing `PILLS_ROLE` kinds (`danger` exists in theme).

- [ ] **Step 7:** Run `.venv/Scripts/python.exe -m pytest -q`. Expected: all PASS. Then take an offscreen screenshot of a mix view after a build on the real library (pool "Whole library", 90 → 135, 20 tracks). Check the `#` column, transition pills, the chart and notes.

- [ ] **Step 8: Checkpoint**: `feat(ui): build mix order, curve chart, locks, drag reorder and export`

---

### Task 8: Try it (with the user)

- [ ] Create a mix, then Build mix order with pool Whole library, 95 → 130, 25 tracks, slow climb. Check that the curve follows the target and the transitions mostly score green or blue.
- [ ] Lock two tracks, then Regenerate unlocked, and check they stayed put.
- [ ] Drag a track and check the scores and heard keys update.
- [ ] Export TXT and M3U, then drop the M3U into FL Studio's browser to check the files load.
- [ ] Ask whether the cost weights feel right (curve vs smooth keys) and tune the defaults if needed.
