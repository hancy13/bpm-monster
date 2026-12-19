# BPM Monster — Milestone 1: Engine Core — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Commits:** the user commits and pushes themselves. At each "Checkpoint" step, stop and tell the user the task is ready, with a suggested commit message. Never run `git commit` and never add a Co-Authored-By trailer.

**Goal:** A tested Python engine that scans a music folder, analyses BPM/key/energy, stores every value with its source and confidence, resolves half/double tempo and disagreements, accepts manual overrides, and can be driven and measured from a small CLI.

**Architecture:** A `src/bpmmonster` package with no UI code. Pure logic (`harmony`, `resolve`) is separate from I/O (`store`, `importers`, `analysis`). `pipeline.py` wires them together; `cli.py` is a thin debug front end. Spec: [docs/spec.md](../spec.md), sections 3–6, 9 (folder only), 11, 12.

**Tech Stack:** Python 3.13 (3.11–3.13 supported), numpy, librosa ≥ 0.10.2, soundfile, mutagen, platformdirs, SQLite (stdlib), pytest.

---

## File structure

```
pyproject.toml                      package + deps + pytest config
.gitignore
src/bpmmonster/__init__.py
src/bpmmonster/__main__.py               `python -m bpmmonster`
src/bpmmonster/cli.py                    scan / list / set / golden commands
src/bpmmonster/pipeline.py               import → analyse → resolve; manual overrides
src/bpmmonster/golden.py                 accuracy report against known-correct values
src/bpmmonster/model/__init__.py
src/bpmmonster/model/values.py           Candidate, Resolved, Source, Flag, FIELDS
src/bpmmonster/harmony/__init__.py
src/bpmmonster/harmony/camelot.py        CamelotKey, parse_key, relation, heard_key
src/bpmmonster/resolve/__init__.py
src/bpmmonster/resolve/genres.py         built-in genre → BPM range table + matching
src/bpmmonster/resolve/bpm.py            resolve_bpm (half/double, agreement, flags)
src/bpmmonster/resolve/key.py            resolve_key
src/bpmmonster/resolve/energy.py         resolve_energy
src/bpmmonster/store/__init__.py
src/bpmmonster/store/db.py               connect() + schema
src/bpmmonster/store/tracks.py           track/candidate/resolved queries
src/bpmmonster/store/backup.py           backup_db (keep last 5)
src/bpmmonster/importers/__init__.py
src/bpmmonster/importers/folder.py       scan_folder, read_file_info, fingerprint
src/bpmmonster/analysis/__init__.py
src/bpmmonster/analysis/tempo.py         estimate_bpm
src/bpmmonster/analysis/key.py           key_from_chroma, estimate_key
src/bpmmonster/analysis/energy.py        raw_energy, scale_energy
src/bpmmonster/analysis/analyze.py       analyze_file, analyze_many (worker processes)
tests/conftest.py                   synthetic audio helpers
tests/test_*.py                     one test file per module
tests/golden/expected.csv           template for the user's known-correct values
```

---

### Task 0: Project setup

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/bpmmonster/__init__.py`, `src/bpmmonster/{model,harmony,resolve,store,importers,analysis}/__init__.py` (all empty), `tests/golden/expected.csv`

Prerequisite: Python 3.13 installed (already on the Windows PC; on the Mac install it from python.org). Not 3.14: librosa depends on numba, which may not support 3.14 yet. The folder should be a git repo (`git init`, done by or with the user).

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "bpmmonster"
version = "0.1.0"
requires-python = ">=3.11,<3.14"
dependencies = [
  "numpy>=1.26",
  "librosa>=0.10.2",
  "soundfile>=0.12",
  "mutagen>=1.47",
  "platformdirs>=4.0",
]

[project.optional-dependencies]
dev = ["pytest>=8"]

[project.scripts]
bpmmonster = "bpmmonster.cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 2: Create `.gitignore`**

```
.venv/
__pycache__/
*.pyc
.pytest_cache/
*.egg-info/
*.sqlite
backups/
```

- [ ] **Step 3: Create empty package files**

Create these as empty files: `src/bpmmonster/__init__.py`, `src/bpmmonster/model/__init__.py`, `src/bpmmonster/harmony/__init__.py`, `src/bpmmonster/resolve/__init__.py`, `src/bpmmonster/store/__init__.py`, `src/bpmmonster/importers/__init__.py`, `src/bpmmonster/analysis/__init__.py`.

- [ ] **Step 4: Create `tests/golden/expected.csv`** (header only; the user fills it in during Task 12)

```
path,bpm,key
```

- [ ] **Step 5: Create the virtual env and install**

Windows (PowerShell):
```powershell
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```
macOS:
```bash
python3.13 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"
```

- [ ] **Step 6: Verify**

Run: `python -c "import bpmmonster, librosa, soundfile, mutagen; print('ok')"`
Expected: `ok`

Run: `pytest`
Expected: `no tests ran` (exit code 5 is fine here)

- [ ] **Step 7: Checkpoint**: tell the user. Suggested message: `chore: project skeleton`

---

### Task 1: Camelot keys (parse and convert)

**Files:**
- Create: `src/bpmmonster/harmony/camelot.py`
- Test: `tests/test_camelot.py`

Camelot mapping reference: `8A` = A minor, `8B` = C major. Moving up a fifth (+7 semitones) is +1 on the wheel. Formula: `number = (7·pitch_class + 5) mod 12` for minor, `+ 8` for major, with 0 shown as 12. 7 is its own inverse mod 12, so `pitch_class = 7·(number − c) mod 12`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_camelot.py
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_camelot.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.harmony.camelot'`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/harmony/camelot.py
"""Camelot wheel keys, key relations, and the key you hear after a tempo stretch."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

_NOTE_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_CAMELOT_RE = re.compile(r"^0?(1[0-2]|[1-9])\s*([ABab])$")
_MUSICAL_RE = re.compile(r"^([A-Ga-g])([#b♯♭]?)\s*(m|min|minor|maj|major)?$")
_SUFFIX_RE = re.compile(r"(?i)\s*(minor|major|min|maj)$")


@dataclass(frozen=True)
class CamelotKey:
    number: int  # 1..12
    letter: str  # "A" = minor, "B" = major

    def __str__(self) -> str:
        return f"{self.number}{self.letter}"

    @property
    def is_minor(self) -> bool:
        return self.letter == "A"


def from_pitch_class(pc: int, minor: bool) -> CamelotKey:
    n = (7 * pc + (5 if minor else 8)) % 12
    return CamelotKey(12 if n == 0 else n, "A" if minor else "B")


def to_pitch_class(key: CamelotKey) -> int:
    c = 5 if key.is_minor else 8
    return (7 * (key.number - c)) % 12


def parse_key(text: str | None) -> CamelotKey | None:
    """Parse '8A', 'Am', 'A minor', 'F#m', 'Bb', ... into a CamelotKey, or None."""
    if not text:
        return None
    s = text.strip()
    m = _CAMELOT_RE.match(s)
    if m:
        return CamelotKey(int(m.group(1)), m.group(2).upper())
    s = _SUFFIX_RE.sub(lambda mm: mm.group(1).lower(), s)
    m = _MUSICAL_RE.match(s)
    if not m:
        return None
    pc = _NOTE_PC[m.group(1).upper()]
    if m.group(2) in ("#", "♯"):
        pc += 1
    elif m.group(2) in ("b", "♭"):
        pc -= 1
    minor = (m.group(3) or "") in ("m", "min", "minor")
    return from_pitch_class(pc % 12, minor)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_camelot.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat(harmony): Camelot key parsing`

---

### Task 2: Key relations and heard key after stretching

**Files:**
- Modify: `src/bpmmonster/harmony/camelot.py` (append)
- Test: `tests/test_heard_key.py`

Rules (spec §7): same; ±1 same letter = adjacent; same number other letter = relative; +2 same letter = boost; everything else = clash. Heard key: `semitones = 12·log2(played_bpm / track_bpm)`; round to the nearest semitone, each semitone = +7 Camelot steps; more than 0.3 semitone from a whole number = detuned.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_heard_key.py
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_heard_key.py -v`
Expected: FAIL with `ImportError: cannot import name 'relation'`

- [ ] **Step 3: Implement** (append to `src/bpmmonster/harmony/camelot.py`)

```python
DETUNE_THRESHOLD = 0.3  # semitones


def relation(a: CamelotKey, b: CamelotKey) -> str:
    """'same' | 'adjacent' | 'relative' | 'boost' | 'clash' for a transition a -> b."""
    if a == b:
        return "same"
    step = (b.number - a.number) % 12
    if a.letter == b.letter:
        if step in (1, 11):
            return "adjacent"
        if step == 2:
            return "boost"
        return "clash"
    return "relative" if step == 0 else "clash"


def shift_semitones(key: CamelotKey, semitones: int) -> CamelotKey:
    return from_pitch_class((to_pitch_class(key) + semitones) % 12, key.is_minor)


@dataclass(frozen=True)
class HeardKey:
    key: CamelotKey
    semitones: float  # exact pitch change
    detuned: bool     # more than DETUNE_THRESHOLD from a whole semitone


def heard_key(key: CamelotKey, track_bpm: float, played_bpm: float,
              pitch_follows_tempo: bool) -> HeardKey:
    if not pitch_follows_tempo or track_bpm == played_bpm:
        return HeardKey(key, 0.0, False)
    st = 12 * math.log2(played_bpm / track_bpm)
    nearest = round(st)
    return HeardKey(shift_semitones(key, nearest), st, abs(st - nearest) > DETUNE_THRESHOLD)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_camelot.py tests/test_heard_key.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat(harmony): key relations and heard key after stretch`

---

### Task 3: Value model and BPM resolver

**Files:**
- Create: `src/bpmmonster/model/values.py`, `src/bpmmonster/resolve/bpm.py`
- Test: `tests/test_resolve_bpm.py`

Algorithm (spec §6):
- manual wins (confidence 1.0)
- each candidate is expanded to ×½, ×1, ×2. Score = **support** (sum of confidences of candidates whose *raw* value is within 2%) + 1.0 if inside the genre range, or + 0.3 if there's no genre and it's inside 75–150, − 0.05 if it's a ½/×2 version (tie-breaker toward raw values)
- confidence = `min(1, s) · s / total`, where `s` = sum of confidences of candidates that have *any* ½/×1/×2 version within 2% of the winner
- flags: `half_double_applied`, `disagreement`, `outside_genre`, `low_confidence` (< 0.5)

- [ ] **Step 1: Create the model** (no test needed; it's plain data used by the tests below)

```python
# src/bpmmonster/model/values.py
"""Values with provenance: every BPM/key/energy candidate knows its source and confidence."""
from __future__ import annotations

from dataclasses import dataclass

FIELDS = ("bpm", "key", "energy")


class Source:
    MANUAL = "manual"
    ANALYSIS = "analysis"
    FILE_TAG = "file_tag"
    GETSONGBPM = "getsongbpm"
    SPOTIFY = "spotify_meta"


class Flag:
    HALF_DOUBLE = "half_double_applied"
    DISAGREEMENT = "disagreement"
    LOW_CONFIDENCE = "low_confidence"
    OUTSIDE_GENRE = "outside_genre"


@dataclass(frozen=True)
class Candidate:
    field: str        # one of FIELDS
    value: str        # bpm/energy as decimal text, key as Camelot text
    source: str       # one of Source.*
    confidence: float # 0..1


@dataclass(frozen=True)
class Resolved:
    value: str | None
    confidence: float
    flags: tuple[str, ...] = ()
```

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_resolve_bpm.py
from bpmmonster.model.values import Candidate, Flag, Source
from bpmmonster.resolve.bpm import resolve_bpm


def c(value, source, conf):
    return Candidate("bpm", str(value), source, conf)


def test_manual_always_wins():
    r = resolve_bpm([c(184.1, Source.ANALYSIS, 0.62), c(90, Source.MANUAL, 1.0)], (88, 100))
    assert r.value == "90.00"
    assert r.confidence == 1.0
    assert r.flags == ()


def test_single_analysis_halved_by_genre():
    r = resolve_bpm([c(184.1, Source.ANALYSIS, 0.62)], (88, 100))
    assert r.value == "92.05"
    assert Flag.HALF_DOUBLE in r.flags
    assert r.confidence == 0.62


def test_online_agreement_halves_analysis_without_genre():
    r = resolve_bpm([c(184.1, Source.ANALYSIS, 0.62), c(92, Source.GETSONGBPM, 0.8)], None)
    assert r.value == "92.00"
    assert Flag.HALF_DOUBLE in r.flags
    assert Flag.DISAGREEMENT not in r.flags
    assert r.confidence == 1.0


def test_real_disagreement_is_flagged():
    r = resolve_bpm([c(128, Source.ANALYSIS, 0.6), c(120, Source.GETSONGBPM, 0.8)], None)
    assert r.value == "120.00"
    assert Flag.DISAGREEMENT in r.flags


def test_likely_zone_keeps_140_instead_of_70():
    r = resolve_bpm([c(140, Source.ANALYSIS, 0.62)], None)
    assert r.value == "140.00"
    assert Flag.HALF_DOUBLE not in r.flags


def test_genre_doubles_for_drum_and_bass():
    r = resolve_bpm([c(87, Source.ANALYSIS, 0.62)], (160, 180))
    assert r.value == "174.00"
    assert Flag.HALF_DOUBLE in r.flags


def test_agreeing_sources_beat_genre_but_flag_it():
    r = resolve_bpm([c(184, Source.ANALYSIS, 0.62), c(184, Source.GETSONGBPM, 0.8)], (88, 100))
    assert r.value == "184.00"
    assert Flag.OUTSIDE_GENRE in r.flags


def test_no_candidates():
    r = resolve_bpm([], None)
    assert r.value is None
    assert Flag.LOW_CONFIDENCE in r.flags


def test_ignores_other_fields():
    r = resolve_bpm([Candidate("key", "8A", Source.ANALYSIS, 0.7), c(124, Source.ANALYSIS, 0.6)], None)
    assert r.value == "124.00"
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_resolve_bpm.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.resolve.bpm'`

- [ ] **Step 4: Implement**

```python
# src/bpmmonster/resolve/bpm.py
"""Pick a track's final BPM from all candidates, fixing half/double tempo errors."""
from __future__ import annotations

from bpmmonster.model.values import Candidate, Flag, Resolved, Source

AGREE_TOL = 0.02
LIKELY_ZONE = (75.0, 150.0)
MULTIPLIERS = (0.5, 1.0, 2.0)
GENRE_BONUS = 1.0
ZONE_BONUS = 0.3
MULTIPLIED_PENALTY = 0.05
LOW_CONFIDENCE = 0.5


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= AGREE_TOL * max(a, b)


def resolve_bpm(cands: list[Candidate], genre_range: tuple[float, float] | None) -> Resolved:
    bpm = [c for c in cands if c.field == "bpm"]
    manual = [c for c in bpm if c.source == Source.MANUAL]
    if manual:
        return Resolved(f"{float(manual[-1].value):.2f}", 1.0, ())
    if not bpm:
        return Resolved(None, 0.0, (Flag.LOW_CONFIDENCE,))

    vals = [(float(c.value), c) for c in bpm]
    total = sum(c.confidence for _, c in vals)

    def support(v: float) -> float:
        return sum(c.confidence for raw, c in vals if _close(raw, v))

    best_v, best_score = vals[0][0], float("-inf")
    for raw, _ in vals:
        for m in MULTIPLIERS:
            v = raw * m
            score = support(v)
            if genre_range:
                if genre_range[0] <= v <= genre_range[1]:
                    score += GENRE_BONUS
            elif LIKELY_ZONE[0] <= v <= LIKELY_ZONE[1]:
                score += ZONE_BONUS
            if m != 1.0:
                score -= MULTIPLIED_PENALTY
            if score > best_score:
                best_v, best_score = v, score

    def fits(raw: float) -> bool:
        return any(_close(raw * m, best_v) for m in MULTIPLIERS)

    s = sum(c.confidence for raw, c in vals if fits(raw))
    confidence = round(min(1.0, s) * (s / total), 3) if total > 0 else 0.0

    flags: list[str] = []
    analysis = [raw for raw, c in vals if c.source == Source.ANALYSIS]
    if analysis and not any(_close(a, best_v) for a in analysis) and any(fits(a) for a in analysis):
        flags.append(Flag.HALF_DOUBLE)
    if any(not fits(raw) for raw, _ in vals):
        flags.append(Flag.DISAGREEMENT)
    if genre_range and not (genre_range[0] <= best_v <= genre_range[1]):
        flags.append(Flag.OUTSIDE_GENRE)
    if confidence < LOW_CONFIDENCE:
        flags.append(Flag.LOW_CONFIDENCE)
    return Resolved(f"{best_v:.2f}", confidence, tuple(flags))
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_resolve_bpm.py -v`
Expected: all PASS

- [ ] **Step 6: Checkpoint**: suggested message: `feat(resolve): BPM resolution with half/double fix`

---

### Task 4: Key and energy resolvers

**Files:**
- Create: `src/bpmmonster/resolve/key.py`, `src/bpmmonster/resolve/energy.py`
- Test: `tests/test_resolve_key_energy.py`

Key rule: manual > a key agreed on by 2+ sources (highest summed confidence) > the single most confident source. Unparseable values are ignored. Energy: manual > highest confidence.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_resolve_key_energy.py
from bpmmonster.model.values import Candidate, Flag, Source
from bpmmonster.resolve.energy import resolve_energy
from bpmmonster.resolve.key import resolve_key


def k(value, source, conf):
    return Candidate("key", value, source, conf)


def e(value, source, conf):
    return Candidate("energy", str(value), source, conf)


def test_key_manual_wins():
    r = resolve_key([k("8A", Source.ANALYSIS, 0.7), k("Fm", Source.MANUAL, 1.0)])
    assert r.value == "4A"
    assert r.confidence == 1.0


def test_key_agreement_beats_single_confident_source():
    r = resolve_key([
        k("8A", Source.ANALYSIS, 0.6),
        k("Am", Source.FILE_TAG, 0.5),
        k("9A", Source.GETSONGBPM, 0.8),
    ])
    assert r.value == "8A"
    assert Flag.DISAGREEMENT in r.flags


def test_key_single_sources_pick_most_confident():
    r = resolve_key([k("8A", Source.ANALYSIS, 0.6), k("9A", Source.GETSONGBPM, 0.8)])
    assert r.value == "9A"
    assert Flag.DISAGREEMENT in r.flags


def test_key_all_agree_no_flags():
    r = resolve_key([k("8A", Source.ANALYSIS, 0.6), k("Am", Source.GETSONGBPM, 0.8)])
    assert r.value == "8A"
    assert r.flags == ()
    assert r.confidence == 1.0


def test_key_ignores_unparseable_and_empty():
    assert resolve_key([k("???", Source.FILE_TAG, 0.5)]).value is None
    assert resolve_key([]).value is None


def test_energy_manual_then_confidence():
    assert resolve_energy([e(6.0, Source.ANALYSIS, 0.6), e(8, Source.MANUAL, 1.0)]).value == "8.0"
    assert resolve_energy([e(6.0, Source.ANALYSIS, 0.6), e(7, Source.GETSONGBPM, 0.5)]).value == "6.0"
    assert resolve_energy([]).value is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_resolve_key_energy.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.resolve.energy'`

- [ ] **Step 3: Implement key**

```python
# src/bpmmonster/resolve/key.py
"""Pick a track's final key (Camelot) from all candidates."""
from __future__ import annotations

from collections import defaultdict

from bpmmonster.harmony.camelot import parse_key
from bpmmonster.model.values import Candidate, Flag, Resolved, Source

LOW_CONFIDENCE = 0.5


def resolve_key(cands: list[Candidate]) -> Resolved:
    keys = [c for c in cands if c.field == "key"]
    manual = [c for c in keys if c.source == Source.MANUAL and parse_key(c.value)]
    if manual:
        return Resolved(str(parse_key(manual[-1].value)), 1.0, ())

    groups: dict[str, list[Candidate]] = defaultdict(list)
    for c in keys:
        parsed = parse_key(c.value)
        if parsed:
            groups[str(parsed)].append(c)
    if not groups:
        return Resolved(None, 0.0, (Flag.LOW_CONFIDENCE,))

    total = sum(c.confidence for g in groups.values() for c in g)
    agreed = {k: g for k, g in groups.items() if len({c.source for c in g}) >= 2}
    if agreed:
        best = max(agreed, key=lambda k: sum(c.confidence for c in agreed[k]))
    else:
        best = max(groups, key=lambda k: max(c.confidence for c in groups[k]))

    s = sum(c.confidence for c in groups[best])
    confidence = round(min(1.0, s) * (s / total), 3)
    flags: list[str] = []
    if len(groups) > 1:
        flags.append(Flag.DISAGREEMENT)
    if confidence < LOW_CONFIDENCE:
        flags.append(Flag.LOW_CONFIDENCE)
    return Resolved(best, confidence, tuple(flags))
```

- [ ] **Step 4: Implement energy**

```python
# src/bpmmonster/resolve/energy.py
"""Pick a track's final energy (1–10)."""
from __future__ import annotations

from bpmmonster.model.values import Candidate, Resolved, Source


def resolve_energy(cands: list[Candidate]) -> Resolved:
    energy = [c for c in cands if c.field == "energy"]
    if not energy:
        return Resolved(None, 0.0, ())
    manual = [c for c in energy if c.source == Source.MANUAL]
    best = manual[-1] if manual else max(energy, key=lambda c: c.confidence)
    confidence = 1.0 if manual else best.confidence
    return Resolved(f"{float(best.value):.1f}", confidence, ())
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_resolve_key_energy.py -v`
Expected: all PASS

- [ ] **Step 6: Checkpoint**: suggested message: `feat(resolve): key and energy resolution`

---

### Task 5: Genre table

**Files:**
- Create: `src/bpmmonster/resolve/genres.py`
- Test: `tests/test_genres.py`

Matching: lower-case, `&` → ` and `, other non-alphanumerics → space, then whole-word alias match. Longer aliases are tried first, so "tech house" wins over "house" and "baile funk" over "funk". The genre text is checked first, then the folder path.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_genres.py
from bpmmonster.resolve.genres import DEFAULT_GENRES, match_genre


def test_simple_match():
    g = match_genre("Reggaeton", None)
    assert (g.name, g.lo, g.hi) == ("reggaeton", 88, 100)


def test_longest_alias_wins():
    assert match_genre("Tech House", None).name == "tech house"
    assert match_genre("Baile Funk", None).name == "baile funk"
    assert match_genre("Funk", None).name == "funk"


def test_aliases_and_punctuation():
    assert match_genre("Latin/Dembow", None).name == "reggaeton"
    assert match_genre("Drum & Bass", None).name == "drum and bass"
    assert match_genre("DnB", None).name == "drum and bass"
    assert match_genre("R&B", None).name == "r and b"


def test_falls_back_to_folder_path():
    g = match_genre(None, r"D:\Music\Dembow Classics\track.mp3")
    assert g.name == "reggaeton"
    assert match_genre("", "/Users/me/Music/Techno/x.wav").name == "techno"


def test_genre_text_beats_folder():
    assert match_genre("House", "/Music/Techno/x.wav").name == "house"


def test_unknown_returns_none():
    assert match_genre("Gregorian chant", "/music/misc/x.mp3") is None
    assert match_genre(None, None) is None


def test_table_is_sane():
    assert len(DEFAULT_GENRES) >= 40
    for g in DEFAULT_GENRES:
        assert 40 <= g.lo < g.hi <= 230, g.name
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_genres.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/resolve/genres.py
"""Built-in genre → typical BPM range table, used to fix half/double tempo."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Genre:
    name: str
    lo: float
    hi: float
    aliases: tuple[str, ...]


def normalize(text: str) -> str:
    text = text.lower().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _g(name: str, lo: float, hi: float, *aliases: str) -> Genre:
    return Genre(normalize(name), lo, hi, tuple(normalize(a) for a in (name, *aliases)))


DEFAULT_GENRES: tuple[Genre, ...] = (
    _g("reggaeton", 88, 100, "dembow", "perreo", "urbano latino"),
    _g("dancehall", 90, 110),
    _g("moombahton", 105, 115),
    _g("hip hop", 80, 100, "hiphop", "rap"),
    _g("trap", 130, 150),
    _g("r&b", 60, 100, "rnb"),
    _g("pop", 95, 130),
    _g("k-pop", 100, 140, "kpop"),
    _g("afrobeats", 95, 115, "afrobeat", "afropop"),
    _g("amapiano", 108, 118),
    _g("afro house", 118, 125),
    _g("house", 118, 130),
    _g("deep house", 115, 125),
    _g("tech house", 122, 130),
    _g("progressive house", 124, 130),
    _g("electro house", 125, 130),
    _g("edm", 124, 132, "big room"),
    _g("techno", 125, 145),
    _g("hard techno", 140, 160),
    _g("trance", 130, 140),
    _g("psytrance", 138, 148, "psy trance"),
    _g("drum and bass", 160, 180, "drum n bass", "dnb", "d and b", "jungle"),
    _g("dubstep", 135, 145),
    _g("uk garage", 128, 140, "garage", "2 step"),
    _g("breakbeat", 125, 140, "breaks"),
    _g("hardstyle", 145, 160),
    _g("hardcore", 160, 200),
    _g("electro", 120, 135),
    _g("disco", 110, 130, "nu disco"),
    _g("funk", 95, 125),
    _g("baile funk", 125, 135, "funk carioca"),
    _g("soul", 70, 110),
    _g("salsa", 150, 210),
    _g("bachata", 120, 140),
    _g("merengue", 120, 160),
    _g("cumbia", 85, 110),
    _g("latin", 90, 130),
    _g("reggae", 60, 95),
    _g("rock", 100, 150),
    _g("indie", 100, 140, "alternative"),
    _g("metal", 100, 180),
    _g("jazz", 80, 160),
    _g("lo-fi", 70, 95, "lofi", "chillhop"),
    _g("downtempo", 80, 110, "chillout", "trip hop"),
    _g("footwork", 155, 165, "juke"),
    _g("jersey club", 135, 145),
    _g("phonk", 120, 150),
    _g("grime", 138, 142),
)

_ALIAS_INDEX: list[tuple[str, Genre]] = sorted(
    ((alias, g) for g in DEFAULT_GENRES for alias in g.aliases),
    key=lambda pair: len(pair[0]),
    reverse=True,
)


def _find(text: str | None) -> Genre | None:
    if not text:
        return None
    padded = f" {normalize(text)} "
    for alias, genre in _ALIAS_INDEX:
        if f" {alias} " in padded:
            return genre
    return None


def match_genre(genre_text: str | None, path: str | None) -> Genre | None:
    """Match the genre tag first, then any folder name in the path."""
    return _find(genre_text) or _find(path)
```

Note: matching the whole path also matches words in the file name. That's acceptable for v1, since the genre tag is checked first.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_genres.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat(resolve): built-in genre BPM table`

---

### Task 6: SQLite store and backups

**Files:**
- Create: `src/bpmmonster/store/db.py`, `src/bpmmonster/store/tracks.py`, `src/bpmmonster/store/backup.py`
- Test: `tests/test_store.py`

The functions take an open connection and don't commit. Callers wrap work in `with conn:`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_store.py
import os
from dataclasses import dataclass

from bpmmonster.model.values import Candidate, Resolved, Source
from bpmmonster.store import tracks as T
from bpmmonster.store.backup import backup_db
from bpmmonster.store.db import connect


@dataclass
class FakeInfo:
    path: str
    file_hash: str
    title: str = "Song"
    artist: str = "Artist"
    duration: float | None = 180.0
    genre: str | None = "House"


def test_insert_update_and_relink(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    a = tmp_path / "a.wav"
    a.write_bytes(b"x")
    tid, action = T.upsert_file_track(conn, FakeInfo(str(a), "h1"))
    assert action == "added"
    assert T.upsert_file_track(conn, FakeInfo(str(a), "h1")) == (tid, "updated")

    b = tmp_path / "b.wav"
    os.replace(a, b)  # file moved
    assert T.upsert_file_track(conn, FakeInfo(str(b), "h1")) == (tid, "relinked")
    assert T.get_track(conn, tid)["path"] == str(b)


def test_candidates_upsert_and_resolved(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    tid, _ = T.upsert_file_track(conn, FakeInfo(str(tmp_path / "a.wav"), "h1"))
    T.set_candidate(conn, tid, Candidate("bpm", "120.00", Source.ANALYSIS, 0.6))
    T.set_candidate(conn, tid, Candidate("bpm", "121.00", Source.ANALYSIS, 0.7))  # replaces
    T.set_candidate(conn, tid, Candidate("key", "8A", Source.FILE_TAG, 0.5))
    assert T.get_candidates(conn, tid, "bpm") == [Candidate("bpm", "121.00", Source.ANALYSIS, 0.7)]
    assert len(T.get_candidates(conn, tid)) == 2

    T.set_resolved(conn, tid, "bpm", Resolved("121.00", 0.7, ("low_confidence", "disagreement")))
    assert T.get_resolved(conn, tid)["bpm"] == Resolved("121.00", 0.7, ("low_confidence", "disagreement"))


def test_needing_analysis_and_mark_analyzed(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    tid, _ = T.upsert_file_track(conn, FakeInfo(str(tmp_path / "a.wav"), "h1"))
    assert [r["id"] for r in T.tracks_needing_analysis(conn)] == [tid]
    T.mark_analyzed(conn, tid, "h1", 0.42)
    assert T.tracks_needing_analysis(conn) == []
    assert T.all_energy_raw(conn) == {tid: 0.42}


def test_mark_missing(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    # real paths are always resolved (read_file_info does it); on macOS /var → /private/var
    tid, _ = T.upsert_file_track(conn, FakeInfo(str((tmp_path / "gone.wav").resolve()), "h1"))
    assert T.mark_missing(conn, str(tmp_path)) == 1
    assert T.get_track(conn, tid)["status"] == "missing"


def test_backup_keeps_last_five(tmp_path):
    db = tmp_path / "lib.sqlite"
    connect(db).close()
    for _ in range(7):
        assert backup_db(db, keep=5) is not None
    assert len(list((tmp_path / "backups").glob("lib-*.sqlite"))) == 5


def test_backup_without_db_does_nothing(tmp_path):
    assert backup_db(tmp_path / "nope.sqlite") is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_store.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `db.py`**

```python
# src/bpmmonster/store/db.py
"""SQLite connection and schema."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  artist TEXT NOT NULL DEFAULT '',
  duration REAL,
  path TEXT UNIQUE,
  file_hash TEXT,
  analyzed_hash TEXT,
  spotify_id TEXT UNIQUE,
  apple_id TEXT UNIQUE,
  genre TEXT,
  time_signature TEXT NOT NULL DEFAULT '4/4' CHECK (time_signature IN ('4/4', '3/4')),
  allow_hard_cut INTEGER NOT NULL DEFAULT 0,
  stretch_mode TEXT NOT NULL DEFAULT 'inherit' CHECK (stretch_mode IN ('inherit', 'pitch', 'keylock')),
  status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'missing', 'failed')),
  status_reason TEXT,
  energy_raw REAL,
  added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_tracks_hash ON tracks(file_hash);
CREATE TABLE IF NOT EXISTS candidates (
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  field TEXT NOT NULL CHECK (field IN ('bpm', 'key', 'energy')),
  source TEXT NOT NULL,
  value TEXT NOT NULL,
  confidence REAL NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (track_id, field, source)
);
CREATE TABLE IF NOT EXISTS resolved (
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  field TEXT NOT NULL,
  value TEXT,
  confidence REAL NOT NULL,
  flags TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (track_id, field)
);
PRAGMA user_version = 1;
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
```

- [ ] **Step 4: Implement `tracks.py`**

```python
# src/bpmmonster/store/tracks.py
"""Queries for tracks, candidates and resolved values. Callers own transactions."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Protocol

from bpmmonster.model.values import Candidate, Resolved


class FileInfoLike(Protocol):
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None
    genre: str | None


def upsert_file_track(conn: sqlite3.Connection, info: FileInfoLike) -> tuple[int, str]:
    """Return (track_id, 'added' | 'updated' | 'relinked')."""
    row = conn.execute("SELECT id FROM tracks WHERE path = ?", (info.path,)).fetchone()
    if row:
        conn.execute(
            "UPDATE tracks SET file_hash = ?, duration = ?, genre = COALESCE(genre, ?), "
            "status = CASE WHEN status = 'missing' THEN 'ok' ELSE status END WHERE id = ?",
            (info.file_hash, info.duration, info.genre, row["id"]),
        )
        return row["id"], "updated"
    for cand in conn.execute("SELECT id, path FROM tracks WHERE file_hash = ?", (info.file_hash,)):
        if cand["path"] and not os.path.exists(cand["path"]):
            conn.execute(
                "UPDATE tracks SET path = ?, status = 'ok', status_reason = NULL WHERE id = ?",
                (info.path, cand["id"]),
            )
            return cand["id"], "relinked"
    cur = conn.execute(
        "INSERT INTO tracks (title, artist, duration, path, file_hash, genre) VALUES (?, ?, ?, ?, ?, ?)",
        (info.title, info.artist, info.duration, info.path, info.file_hash, info.genre),
    )
    return cur.lastrowid, "added"


def get_track(conn: sqlite3.Connection, track_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()


def get_track_by_path(conn: sqlite3.Connection, path: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM tracks WHERE path = ?", (path,)).fetchone()


def list_tracks(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM tracks ORDER BY artist, title").fetchall()


def set_candidate(conn: sqlite3.Connection, track_id: int, c: Candidate) -> None:
    conn.execute(
        "INSERT INTO candidates (track_id, field, source, value, confidence) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(track_id, field, source) DO UPDATE SET value = excluded.value, "
        "confidence = excluded.confidence, created_at = datetime('now')",
        (track_id, c.field, c.source, c.value, c.confidence),
    )


def get_candidates(conn: sqlite3.Connection, track_id: int, field: str | None = None) -> list[Candidate]:
    sql = "SELECT field, value, source, confidence FROM candidates WHERE track_id = ?"
    args: tuple = (track_id,)
    if field:
        sql += " AND field = ?"
        args += (field,)
    sql += " ORDER BY field, source"
    return [Candidate(r["field"], r["value"], r["source"], r["confidence"]) for r in conn.execute(sql, args)]


def set_resolved(conn: sqlite3.Connection, track_id: int, field: str, r: Resolved) -> None:
    conn.execute(
        "INSERT INTO resolved (track_id, field, value, confidence, flags) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(track_id, field) DO UPDATE SET value = excluded.value, "
        "confidence = excluded.confidence, flags = excluded.flags",
        (track_id, field, r.value, r.confidence, ",".join(r.flags)),
    )


def get_resolved(conn: sqlite3.Connection, track_id: int) -> dict[str, Resolved]:
    rows = conn.execute("SELECT field, value, confidence, flags FROM resolved WHERE track_id = ?", (track_id,))
    return {
        r["field"]: Resolved(r["value"], r["confidence"], tuple(f for f in r["flags"].split(",") if f))
        for r in rows
    }


def tracks_needing_analysis(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, path, file_hash FROM tracks WHERE path IS NOT NULL AND status != 'missing' "
        "AND (analyzed_hash IS NULL OR analyzed_hash != file_hash) ORDER BY id"
    ).fetchall()


def mark_analyzed(conn: sqlite3.Connection, track_id: int, file_hash: str, energy_raw: float | None) -> None:
    conn.execute(
        "UPDATE tracks SET analyzed_hash = ?, energy_raw = ? WHERE id = ?",
        (file_hash, energy_raw, track_id),
    )


def set_status(conn: sqlite3.Connection, track_id: int, status: str, reason: str | None) -> None:
    conn.execute("UPDATE tracks SET status = ?, status_reason = ? WHERE id = ?", (status, reason, track_id))


def all_energy_raw(conn: sqlite3.Connection) -> dict[int, float]:
    rows = conn.execute("SELECT id, energy_raw FROM tracks WHERE energy_raw IS NOT NULL")
    return {r["id"]: r["energy_raw"] for r in rows}


def mark_missing(conn: sqlite3.Connection, root: str) -> int:
    """Mark tracks under `root` whose file no longer exists. Returns how many."""
    root_res = str(Path(root).resolve())
    count = 0
    rows = conn.execute("SELECT id, path FROM tracks WHERE path IS NOT NULL AND status != 'missing'").fetchall()
    for r in rows:
        if r["path"].startswith(root_res) and not os.path.exists(r["path"]):
            set_status(conn, r["id"], "missing", "file not found")
            count += 1
    return count
```

- [ ] **Step 5: Implement `backup.py`**

```python
# src/bpmmonster/store/backup.py
"""Copy the database to backups/ at startup, keeping the newest few."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path


def backup_db(db_path: str | Path, keep: int = 5) -> Path | None:
    db_path = Path(db_path)
    if not db_path.exists():
        return None
    bdir = db_path.parent / "backups"
    bdir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = bdir / f"{db_path.stem}-{stamp}.sqlite"
    src = sqlite3.connect(str(db_path))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    for old in sorted(bdir.glob(f"{db_path.stem}-*.sqlite"))[:-keep]:
        old.unlink()
    return target
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/test_store.py -v`
Expected: all PASS

- [ ] **Step 7: Checkpoint**: suggested message: `feat(store): SQLite schema, track queries, backups`

---

### Task 7: Folder scanner

**Files:**
- Create: `src/bpmmonster/importers/folder.py`, `tests/conftest.py`
- Test: `tests/test_folder.py`

The fingerprint is SHA-1 of (size + first 256 KB + last 256 KB): fast, and it survives renames and moves. When tags are missing, an `Artist - Title` file name is used.

- [ ] **Step 1: Create shared test helpers**

```python
# tests/conftest.py
import numpy as np
import pytest
import soundfile as sf

SR = 22050


def click_track(bpm: float, secs: float = 20.0, sr: int = SR) -> np.ndarray:
    import librosa
    times = np.arange(0, secs, 60.0 / bpm)
    return librosa.clicks(times=times, sr=sr, length=int(sr * secs)).astype(np.float32)


def tone(freqs: list[float], secs: float = 8.0, sr: int = SR, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(sr * secs)) / sr
    y = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
    return (amp * y).astype(np.float32)


@pytest.fixture
def write_wav():
    def _write(path, y, sr=SR):
        path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(path), y, sr)
        return path
    return _write
```

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_folder.py
from conftest import tone
from bpmmonster.importers.folder import fingerprint, read_file_info, scan_folder


def test_scan_finds_audio_recursively_and_skips_other_files(tmp_path, write_wav):
    write_wav(tmp_path / "DJ X - Song Y.wav", tone([440.0], secs=1))
    write_wav(tmp_path / "sub" / "Solo.wav", tone([330.0], secs=1))
    (tmp_path / "notes.txt").write_text("hi")
    infos, failures = scan_folder(tmp_path)
    assert failures == []
    assert sorted(i.title for i in infos) == ["Solo", "Song Y"]
    song = next(i for i in infos if i.title == "Song Y")
    assert song.artist == "DJ X"
    assert song.duration is not None and abs(song.duration - 1.0) < 0.05
    assert len(song.file_hash) == 40


def test_fingerprint_stable_and_content_based(tmp_path, write_wav):
    a = write_wav(tmp_path / "a.wav", tone([440.0], secs=1))
    b = write_wav(tmp_path / "b.wav", tone([440.0], secs=1))
    c = write_wav(tmp_path / "c.wav", tone([220.0], secs=1))
    assert fingerprint(a) == fingerprint(a) == fingerprint(b)
    assert fingerprint(a) != fingerprint(c)


def test_untagged_file_without_dash_uses_stem(tmp_path, write_wav):
    p = write_wav(tmp_path / "Bruja.wav", tone([440.0], secs=1))
    info = read_file_info(p)
    assert (info.artist, info.title) == ("", "Bruja")
    assert info.tag_bpm is None and info.tag_key is None
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `pytest tests/test_folder.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.importers.folder'`

- [ ] **Step 4: Implement**

```python
# src/bpmmonster/importers/folder.py
"""Scan a folder of audio files and read their tags."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

import mutagen
import soundfile as sf
from mutagen.easyid3 import EasyID3

AUDIO_EXTS = {".mp3", ".wav", ".flac", ".aiff", ".aif", ".m4a"}
CHUNK = 256 * 1024

EasyID3.RegisterTextKey("initialkey", "TKEY")


@dataclass(frozen=True)
class FileInfo:
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None
    genre: str | None
    tag_bpm: float | None
    tag_key: str | None


def fingerprint(path: str | Path) -> str:
    size = os.path.getsize(path)
    h = hashlib.sha1(str(size).encode())
    with open(path, "rb") as f:
        h.update(f.read(CHUNK))
        if size > 2 * CHUNK:
            f.seek(-CHUNK, os.SEEK_END)
            h.update(f.read(CHUNK))
    return h.hexdigest()


def _first(tags, *names: str) -> str | None:
    for name in names:
        try:
            v = tags.get(name)
        except Exception:
            v = None
        if v:
            text = str(v[0] if isinstance(v, list) else v).strip()
            if text:
                return text
    return None


def read_file_info(path: str | Path) -> FileInfo:
    p = Path(path)
    artist, title = "", p.stem
    if " - " in p.stem:
        artist, title = (s.strip() for s in p.stem.split(" - ", 1))
    duration: float | None = None
    genre = tag_key = None
    tag_bpm: float | None = None
    try:
        mf = mutagen.File(str(p), easy=True)
    except Exception:
        mf = None
    if mf is not None:
        if getattr(mf, "info", None) is not None:
            duration = float(mf.info.length)
        tags = mf.tags if mf.tags is not None else {}
        title = _first(tags, "title") or title
        artist = _first(tags, "artist") or artist
        genre = _first(tags, "genre")
        tag_key = _first(tags, "initialkey", "key")
        bpm_text = _first(tags, "bpm")
        try:
            tag_bpm = float(bpm_text) if bpm_text else None
        except ValueError:
            tag_bpm = None
        if tag_bpm is not None and tag_bpm <= 0:
            tag_bpm = None
    if duration is None:
        try:
            duration = float(sf.info(str(p)).duration)
        except Exception:
            pass
    return FileInfo(str(p.resolve()), fingerprint(p), title, artist, duration, genre, tag_bpm, tag_key)


def scan_folder(root: str | Path) -> tuple[list[FileInfo], list[tuple[str, str]]]:
    """Return (infos, failures) where failures are (path, reason)."""
    infos: list[FileInfo] = []
    failures: list[tuple[str, str]] = []
    for p in sorted(Path(root).rglob("*")):
        if not p.is_file() or p.suffix.lower() not in AUDIO_EXTS:
            continue
        try:
            infos.append(read_file_info(p))
        except Exception as exc:
            failures.append((str(p), f"{type(exc).__name__}: {exc}"))
    return infos, failures
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_folder.py -v`
Expected: all PASS

- [ ] **Step 6: Checkpoint**: suggested message: `feat(importers): folder scanner with tags and fingerprints`

---

### Task 8: Audio analysis (tempo, key, energy)

**Files:**
- Create: `src/bpmmonster/analysis/tempo.py`, `src/bpmmonster/analysis/key.py`, `src/bpmmonster/analysis/energy.py`, `src/bpmmonster/analysis/analyze.py`
- Test: `tests/test_analysis.py`

Notes:
- Tempo: librosa's tempo grid is coarse (~±2.5% near 120), so BPM is refined from the beat positions: `60·(n−1)/(t_last − t_first)`. Confidence comes from beat-interval regularity, capped at 0.7 so online sources (0.8) outrank local analysis.
- Key: mean chroma correlated with Krumhansl–Kessler profiles for all 24 keys. Confidence comes from the margin to the runner-up, also capped at 0.7.
- Energy: raw = 0.5·loudness + 0.25·brightness + 0.25·busyness, then ranked across the library onto 1–10.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_analysis.py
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_analysis.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.analysis.analyze'`

- [ ] **Step 3: Implement tempo**

```python
# src/bpmmonster/analysis/tempo.py
"""Local BPM estimate. Half/double errors are fixed later by the resolver."""
from __future__ import annotations

import librosa
import numpy as np

MAX_CONF = 0.7
MIN_CONF = 0.2


def estimate_bpm(y: np.ndarray, sr: int) -> tuple[float, float]:
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
    tempo = float(np.atleast_1d(tempo)[0])
    times = librosa.frames_to_time(beats, sr=sr)
    if len(times) < 4:
        if tempo <= 0:
            raise ValueError("no beat found")
        return tempo, MIN_CONF
    intervals = np.diff(times)
    bpm = 60.0 * (len(times) - 1) / float(times[-1] - times[0])
    cv = float(np.std(intervals) / np.mean(intervals))
    conf = float(np.clip(1.0 - 5.0 * cv, MIN_CONF, MAX_CONF))
    return bpm, conf
```

- [ ] **Step 4: Implement key**

```python
# src/bpmmonster/analysis/key.py
"""Local key estimate: chroma vs Krumhansl–Kessler key profiles."""
from __future__ import annotations

import librosa
import numpy as np

from bpmmonster.harmony.camelot import CamelotKey, from_pitch_class

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
MAX_CONF = 0.7
MIN_CONF = 0.1


def key_from_chroma(chroma_mean: np.ndarray) -> tuple[CamelotKey, float]:
    """chroma_mean: 12 values, index 0 = C."""
    if float(np.std(chroma_mean)) < 1e-9:
        raise ValueError("no tonal content")
    scores = []
    for pc in range(12):
        for minor, profile in ((False, MAJOR), (True, MINOR)):
            r = float(np.corrcoef(chroma_mean, np.roll(profile, pc))[0, 1])
            scores.append((r, pc, minor))
    scores.sort(key=lambda s: s[0], reverse=True)
    (r1, pc, minor), (r2, _, _) = scores[0], scores[1]
    conf = float(np.clip(max(r1, 0.0) * min(1.0, (r1 - r2) / 0.1), MIN_CONF, MAX_CONF))
    return from_pitch_class(pc, minor), conf


def estimate_key(y: np.ndarray, sr: int) -> tuple[CamelotKey, float]:
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    return key_from_chroma(chroma.mean(axis=1))
```

- [ ] **Step 5: Implement energy**

```python
# src/bpmmonster/analysis/energy.py
"""Energy: loudness + brightness + rhythmic busyness, ranked across the library to 1–10."""
from __future__ import annotations

import librosa
import numpy as np


def raw_energy(y: np.ndarray, sr: int) -> float:
    rms = librosa.feature.rms(y=y)[0]
    loud = float(np.clip((20 * np.log10(float(np.mean(rms)) + 1e-9) + 60) / 60, 0, 1))
    centroid = float(np.mean(librosa.feature.spectral_centroid(y=y, sr=sr)[0])) / (sr / 2)
    bright = min(centroid * 4, 1.0)
    duration = len(y) / sr
    onsets = librosa.onset.onset_detect(y=y, sr=sr, units="time")
    busy = min(len(onsets) / duration / 8.0, 1.0) if duration > 0 else 0.0
    return 0.5 * loud + 0.25 * bright + 0.25 * busy


def scale_energy(raws: dict[int, float]) -> dict[int, float]:
    """Rank tracks by raw energy and spread them evenly over 1..10."""
    if not raws:
        return {}
    if len(raws) == 1:
        return {k: 5.0 for k in raws}
    order = sorted(raws, key=lambda k: raws[k])
    n = len(order)
    return {k: round(1 + 9 * i / (n - 1), 1) for i, k in enumerate(order)}
```

- [ ] **Step 6: Implement analyze**

```python
# src/bpmmonster/analysis/analyze.py
"""Analyse audio files, in worker processes so one bad file can't crash the app."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Callable

import librosa

from bpmmonster.analysis.energy import raw_energy
from bpmmonster.analysis.key import estimate_key
from bpmmonster.analysis.tempo import estimate_bpm

SR = 22050
MIN_SECONDS = 2.0


@dataclass(frozen=True)
class AnalysisResult:
    path: str
    bpm: float | None = None
    bpm_conf: float = 0.0
    key: str | None = None
    key_conf: float = 0.0
    energy_raw: float | None = None
    error: str | None = None


def analyze_file(path: str) -> AnalysisResult:
    try:
        y, sr = librosa.load(path, sr=SR, mono=True)
        if len(y) < SR * MIN_SECONDS:
            raise ValueError("audio shorter than 2 seconds")
        bpm, bpm_conf = estimate_bpm(y, sr)
        key, key_conf = estimate_key(y, sr)
        return AnalysisResult(path, bpm, bpm_conf, str(key), key_conf, raw_energy(y, sr))
    except Exception as exc:
        return AnalysisResult(path, error=f"{type(exc).__name__}: {exc}")


def analyze_many(paths: list[str], workers: int | None = None,
                 on_result: Callable[[AnalysisResult], None] | None = None) -> list[AnalysisResult]:
    results: list[AnalysisResult] = []

    def emit(r: AnalysisResult) -> None:
        results.append(r)
        if on_result:
            on_result(r)

    if workers == 1 or len(paths) <= 1:
        for p in paths:
            emit(analyze_file(p))
        return results
    with ProcessPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(analyze_file, p): p for p in paths}
        for fut in as_completed(futures):
            try:
                emit(fut.result())
            except Exception as exc:  # the worker process itself died
                emit(AnalysisResult(futures[fut], error=f"worker crashed: {exc}"))
    return results
```

- [ ] **Step 7: Run tests to verify they pass**

Run: `pytest tests/test_analysis.py -v`
Expected: all PASS. If `test_estimate_bpm_on_click_track` fails for one tempo, print `est` and check whether beat_track dropped beats on the synthetic clicks. Don't loosen the 1% tolerance; fix the refinement instead.

- [ ] **Step 8: Checkpoint**: suggested message: `feat(analysis): local tempo, key and energy`

---

### Task 9: Pipeline (import → analyse → resolve, manual overrides)

**Files:**
- Create: `src/bpmmonster/pipeline.py`
- Test: `tests/test_pipeline.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_pipeline.py
import os

import pytest

from conftest import click_track
from bpmmonster.model.values import Source
from bpmmonster.pipeline import analyze_pending, import_folder, resolve_all, set_manual
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect


@pytest.fixture
def lib(tmp_path, write_wav):
    music = tmp_path / "music"
    write_wav(music / "DJ A - Clicks.wav", click_track(120.0, secs=15))
    conn = connect(tmp_path / "lib.sqlite")
    return conn, music


def only_track(conn):
    rows = T.list_tracks(conn)
    assert len(rows) == 1
    return rows[0]["id"]


def test_full_flow(lib):
    conn, music = lib
    rep = import_folder(conn, music)
    assert (rep.added, rep.failed) == (1, [])
    analyze_pending(conn, workers=1)
    resolve_all(conn)
    tid = only_track(conn)
    res = T.get_resolved(conn, tid)
    assert abs(float(res["bpm"].value) - 120.0) < 1.2
    assert res["energy"].value == "5.0"  # single track → middle of the scale
    assert {c.source for c in T.get_candidates(conn, tid, "bpm")} == {Source.ANALYSIS}


def test_manual_override_survives_reanalysis_and_rescan(lib):
    conn, music = lib
    import_folder(conn, music)
    analyze_pending(conn, workers=1)
    tid = only_track(conn)
    set_manual(conn, tid, "bpm", "121")
    assert T.get_resolved(conn, tid)["bpm"].value == "121.00"
    import_folder(conn, music)
    assert analyze_pending(conn, workers=1) == []  # nothing changed, nothing re-analysed
    resolve_all(conn)
    assert T.get_resolved(conn, tid)["bpm"].value == "121.00"


def test_set_manual_validates(lib):
    conn, music = lib
    import_folder(conn, music)
    tid = only_track(conn)
    with pytest.raises(ValueError):
        set_manual(conn, tid, "bpm", "-5")
    with pytest.raises(ValueError):
        set_manual(conn, tid, "key", "H#")
    with pytest.raises(ValueError):
        set_manual(conn, tid, "energy", "11")
    set_manual(conn, tid, "key", "Am")
    assert T.get_resolved(conn, tid)["key"].value == "8A"


def test_moved_file_keeps_its_data(lib):
    conn, music = lib
    import_folder(conn, music)
    tid = only_track(conn)
    set_manual(conn, tid, "bpm", "121")
    (music / "moved").mkdir()
    os.replace(music / "DJ A - Clicks.wav", music / "moved" / "renamed.wav")
    rep = import_folder(conn, music)
    assert rep.relinked == 1 and rep.added == 0
    assert only_track(conn) == tid
    assert T.get_resolved(conn, tid)["bpm"].value == "121.00"


def test_broken_file_is_marked_failed(lib, tmp_path):
    conn, music = lib
    (music / "broken.mp3").write_bytes(b"not audio at all")
    import_folder(conn, music)
    analyze_pending(conn, workers=1)
    statuses = {r["title"]: r["status"] for r in T.list_tracks(conn)}
    assert statuses["broken"] == "failed"
    assert statuses["Clicks"] == "ok"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_pipeline.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.pipeline'`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/pipeline.py
"""Wires import → analysis → resolution, plus manual overrides."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from bpmmonster.analysis.analyze import AnalysisResult, analyze_many
from bpmmonster.analysis.energy import scale_energy
from bpmmonster.harmony.camelot import parse_key
from bpmmonster.importers.folder import scan_folder
from bpmmonster.model.values import FIELDS, Candidate, Source
from bpmmonster.resolve.bpm import resolve_bpm
from bpmmonster.resolve.energy import resolve_energy
from bpmmonster.resolve.genres import match_genre
from bpmmonster.resolve.key import resolve_key
from bpmmonster.store import tracks as T

FILE_TAG_CONF = 0.5
ANALYSIS_ENERGY_CONF = 0.6


@dataclass
class ImportReport:
    added: int = 0
    updated: int = 0
    relinked: int = 0
    missing: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)


def import_folder(conn: sqlite3.Connection, root: str | Path) -> ImportReport:
    infos, failures = scan_folder(root)
    rep = ImportReport(failed=list(failures))
    with conn:
        for info in infos:
            tid, action = T.upsert_file_track(conn, info)
            setattr(rep, action, getattr(rep, action) + 1)
            if info.tag_bpm:
                T.set_candidate(conn, tid, Candidate("bpm", f"{info.tag_bpm:.2f}", Source.FILE_TAG, FILE_TAG_CONF))
            key = parse_key(info.tag_key)
            if key:
                T.set_candidate(conn, tid, Candidate("key", str(key), Source.FILE_TAG, FILE_TAG_CONF))
        rep.missing = T.mark_missing(conn, str(root))
    return rep


def analyze_pending(conn: sqlite3.Connection, workers: int | None = None,
                    on_result: Callable[[AnalysisResult], None] | None = None) -> list[AnalysisResult]:
    rows = T.tracks_needing_analysis(conn)
    by_path = {r["path"]: (r["id"], r["file_hash"]) for r in rows}
    results = analyze_many(list(by_path), workers=workers, on_result=on_result)
    with conn:
        for r in results:
            tid, file_hash = by_path[r.path]
            if r.error:
                T.set_status(conn, tid, "failed", r.error)
                T.mark_analyzed(conn, tid, file_hash, None)  # don't retry until the file changes
                continue
            T.set_status(conn, tid, "ok", None)
            T.set_candidate(conn, tid, Candidate("bpm", f"{r.bpm:.2f}", Source.ANALYSIS, r.bpm_conf))
            T.set_candidate(conn, tid, Candidate("key", r.key, Source.ANALYSIS, r.key_conf))
            T.mark_analyzed(conn, tid, file_hash, r.energy_raw)
        if results:
            rescale_energy(conn)
    if results:
        resolve_all(conn)
    return results


def rescale_energy(conn: sqlite3.Connection) -> None:
    for tid, value in scale_energy(T.all_energy_raw(conn)).items():
        T.set_candidate(conn, tid, Candidate("energy", f"{value:.1f}", Source.ANALYSIS, ANALYSIS_ENERGY_CONF))


def resolve_track(conn: sqlite3.Connection, track_id: int) -> None:
    row = T.get_track(conn, track_id)
    cands = T.get_candidates(conn, track_id)
    genre = match_genre(row["genre"], row["path"])
    T.set_resolved(conn, track_id, "bpm", resolve_bpm(cands, (genre.lo, genre.hi) if genre else None))
    T.set_resolved(conn, track_id, "key", resolve_key(cands))
    T.set_resolved(conn, track_id, "energy", resolve_energy(cands))


def resolve_all(conn: sqlite3.Connection) -> None:
    with conn:
        for row in T.list_tracks(conn):
            resolve_track(conn, row["id"])


def set_manual(conn: sqlite3.Connection, track_id: int, field_name: str, value: str) -> None:
    if field_name not in FIELDS:
        raise ValueError(f"unknown field {field_name!r}")
    if field_name == "bpm":
        bpm = float(value)
        if not 20 <= bpm <= 300:
            raise ValueError("BPM must be between 20 and 300")
        text = f"{bpm:.2f}"
    elif field_name == "key":
        key = parse_key(value)
        if key is None:
            raise ValueError(f"can't read key {value!r}; use e.g. 8A or Am")
        text = str(key)
    else:
        energy = float(value)
        if not 1 <= energy <= 10:
            raise ValueError("energy must be between 1 and 10")
        text = f"{energy:.1f}"
    with conn:
        T.set_candidate(conn, track_id, Candidate(field_name, text, Source.MANUAL, 1.0))
        resolve_track(conn, track_id)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_pipeline.py -v`
Expected: all PASS

- [ ] **Step 5: Run the whole suite**

Run: `pytest`
Expected: all PASS

- [ ] **Step 6: Checkpoint**: suggested message: `feat: import/analyse/resolve pipeline with manual overrides`

---

### Task 10: Golden-set accuracy report

**Files:**
- Create: `src/bpmmonster/golden.py`
- Test: `tests/test_golden.py`

CSV columns: `path,bpm,key` (either value may be blank). Relative paths are resolved against the CSV's folder. BPM counts as correct within ±1.0 BPM. Key counts as correct when it's the same Camelot key.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_golden.py
from dataclasses import dataclass

from bpmmonster.golden import golden_report
from bpmmonster.model.values import Resolved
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


def test_golden_report(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    a = str((tmp_path / "a.wav").resolve())
    b = str((tmp_path / "b.wav").resolve())
    ta, _ = T.upsert_file_track(conn, Info(a, "h1"))
    tb, _ = T.upsert_file_track(conn, Info(b, "h2"))
    T.set_resolved(conn, ta, "bpm", Resolved("92.40", 1.0))
    T.set_resolved(conn, ta, "key", Resolved("8A", 1.0))
    T.set_resolved(conn, tb, "bpm", Resolved("184.00", 0.6))
    T.set_resolved(conn, tb, "key", Resolved("9A", 0.6))
    csv = tmp_path / "expected.csv"
    csv.write_text("path,bpm,key\na.wav,92,Am\nb.wav,92,8A\nmissing.wav,100,1A\n", encoding="utf-8")

    rep = golden_report(conn, csv)
    assert (rep.bpm_correct, rep.bpm_total) == (1, 2)
    assert (rep.key_correct, rep.key_total) == (1, 2)
    assert rep.not_found == [str((tmp_path / "missing.wav").resolve())]
    wrong = [r for r in rep.rows if r.bpm_ok is False]
    assert wrong[0].got_bpm == "184.00"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_golden.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.golden'`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/golden.py
"""Compare resolved values against a CSV of known-correct BPM/key values."""
from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from bpmmonster.harmony.camelot import parse_key
from bpmmonster.store import tracks as T

BPM_TOLERANCE = 1.0


@dataclass
class GoldenRow:
    path: str
    title: str
    expected_bpm: float | None
    expected_key: str | None
    got_bpm: str | None
    got_key: str | None
    bpm_ok: bool | None
    key_ok: bool | None


@dataclass
class GoldenReport:
    rows: list[GoldenRow] = field(default_factory=list)
    not_found: list[str] = field(default_factory=list)

    @property
    def bpm_total(self) -> int:
        return sum(r.bpm_ok is not None for r in self.rows)

    @property
    def bpm_correct(self) -> int:
        return sum(r.bpm_ok is True for r in self.rows)

    @property
    def key_total(self) -> int:
        return sum(r.key_ok is not None for r in self.rows)

    @property
    def key_correct(self) -> int:
        return sum(r.key_ok is True for r in self.rows)


def golden_report(conn: sqlite3.Connection, csv_path: str | Path) -> GoldenReport:
    csv_path = Path(csv_path)
    rep = GoldenReport()
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        for line in csv.DictReader(f):
            p = Path(line["path"])
            if not p.is_absolute():
                p = csv_path.parent / p
            path = str(p.resolve())
            track = T.get_track_by_path(conn, path)
            if track is None:
                rep.not_found.append(path)
                continue
            res = T.get_resolved(conn, track["id"])
            got_bpm = res["bpm"].value if "bpm" in res else None
            got_key = res["key"].value if "key" in res else None
            exp_bpm = float(line["bpm"]) if (line.get("bpm") or "").strip() else None
            exp_key_parsed = parse_key(line.get("key"))
            exp_key = str(exp_key_parsed) if exp_key_parsed else None
            bpm_ok = None if exp_bpm is None else (got_bpm is not None and abs(float(got_bpm) - exp_bpm) <= BPM_TOLERANCE)
            key_ok = None if exp_key is None else (got_key == exp_key)
            rep.rows.append(GoldenRow(path, track["title"], exp_bpm, exp_key, got_bpm, got_key, bpm_ok, key_ok))
    return rep
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_golden.py -v`
Expected: PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat: golden-set accuracy report`

---

### Task 11: Debug CLI

**Files:**
- Create: `src/bpmmonster/cli.py`, `src/bpmmonster/__main__.py`
- Test: `tests/test_cli.py`

Commands: `scan FOLDER [--workers N]`, `list [--checks]`, `set TRACK_ID FIELD VALUE`, `golden CSV`. Global `--db PATH` (default: the per-user data folder from platformdirs). A backup is made on every run.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_cli.py
from conftest import click_track
from bpmmonster.cli import main


def test_scan_list_set_golden(tmp_path, write_wav, capsys):
    music = tmp_path / "music"
    write_wav(music / "DJ A - Clicks.wav", click_track(120.0, secs=12))
    db = str(tmp_path / "lib.sqlite")

    assert main(["--db", db, "scan", str(music), "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "1 added" in out

    assert main(["--db", db, "list"]) == 0
    out = capsys.readouterr().out
    assert "DJ A - Clicks" in out

    assert main(["--db", db, "set", "1", "bpm", "121"]) == 0
    assert main(["--db", db, "list"]) == 0
    assert "121.00" in capsys.readouterr().out

    assert main(["--db", db, "set", "1", "key", "nonsense"]) == 2
    assert "can't read key" in capsys.readouterr().err

    csv = music / "expected.csv"
    csv.write_text("path,bpm,key\nDJ A - Clicks.wav,121,\n", encoding="utf-8")
    assert main(["--db", db, "golden", str(csv)]) == 0
    assert "BPM 1/1" in capsys.readouterr().out
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_cli.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'bpmmonster.cli'`

- [ ] **Step 3: Implement `cli.py`**

```python
# src/bpmmonster/cli.py
"""Small debug CLI for the engine (the real UI comes in milestone 2)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import platformdirs

from bpmmonster.golden import golden_report
from bpmmonster.model.values import FIELDS
from bpmmonster.pipeline import analyze_pending, import_folder, set_manual
from bpmmonster.store import tracks as T
from bpmmonster.store.backup import backup_db
from bpmmonster.store.db import connect


def default_db_path() -> Path:
    return Path(platformdirs.user_data_dir("bpmmonster", appauthor=False)) / "library.sqlite"


def cmd_scan(conn, args) -> int:
    rep = import_folder(conn, args.folder)
    print(f"{rep.added} added, {rep.updated} updated, {rep.relinked} relinked, {rep.missing} missing")
    for path, reason in rep.failed:
        print(f"  skipped {path}: {reason}")

    def progress(r):
        status = f"error: {r.error}" if r.error else f"{r.bpm:.1f} BPM, {r.key}"
        print(f"  analysed {Path(r.path).name}: {status}")

    results = analyze_pending(conn, workers=args.workers, on_result=progress)
    print(f"{len(results)} analysed")
    return 0


def cmd_list(conn, args) -> int:
    for row in T.list_tracks(conn):
        res = T.get_resolved(conn, row["id"])
        flags = sorted({f for r in res.values() for f in r.flags})
        if row["status"] != "ok":
            flags.insert(0, row["status"])
        if args.checks and not flags:
            continue
        name = f"{row['artist']} - {row['title']}" if row["artist"] else row["title"]
        bpm = res["bpm"].value if "bpm" in res and res["bpm"].value else "-"
        key = res["key"].value if "key" in res and res["key"].value else "-"
        energy = res["energy"].value if "energy" in res and res["energy"].value else "-"
        print(f"{row['id']:>4}  {name[:44]:<44}  {bpm:>7}  {key:>4}  {energy:>4}  {row['time_signature']}  {' '.join(flags)}")
    return 0


def cmd_set(conn, args) -> int:
    if T.get_track(conn, args.track_id) is None:
        print(f"no track with id {args.track_id}", file=sys.stderr)
        return 2
    try:
        set_manual(conn, args.track_id, args.field, args.value)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"track {args.track_id}: {args.field} set to {args.value} (manual)")
    return 0


def cmd_golden(conn, args) -> int:
    rep = golden_report(conn, args.csv)
    for r in rep.rows:
        if r.bpm_ok is False or r.key_ok is False:
            print(f"  {r.title}: BPM {r.got_bpm} (expected {r.expected_bpm}), key {r.got_key} (expected {r.expected_key})")
    for path in rep.not_found:
        print(f"  not in library: {path}")
    print(f"BPM {rep.bpm_correct}/{rep.bpm_total}, key {rep.key_correct}/{rep.key_total}")
    return 0


COMMANDS = {"scan": cmd_scan, "list": cmd_list, "set": cmd_set, "golden": cmd_golden}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bpmmonster", description="BPM Monster engine (debug CLI)")
    p.add_argument("--db", type=Path, default=None, help="library database file")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="import a folder and analyse new/changed files")
    s.add_argument("folder", type=Path)
    s.add_argument("--workers", type=int, default=None)
    ls = sub.add_parser("list", help="show tracks with resolved values")
    ls.add_argument("--checks", action="store_true", help="only tracks that need checking")
    st = sub.add_parser("set", help="manual override (always wins)")
    st.add_argument("track_id", type=int)
    st.add_argument("field", choices=FIELDS)
    st.add_argument("value")
    g = sub.add_parser("golden", help="accuracy against a CSV of known-correct values")
    g.add_argument("csv", type=Path)
    args = p.parse_args(argv)

    db_path: Path = args.db or default_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_db(db_path)
    conn = connect(db_path)
    try:
        return COMMANDS[args.cmd](conn, args)
    finally:
        conn.close()
```

- [ ] **Step 4: Implement `__main__.py`** (the `__name__` guard is required for worker processes on Windows and macOS)

```python
# src/bpmmonster/__main__.py
from bpmmonster.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/test_cli.py -v`
Expected: PASS

Run: `pytest`
Expected: all PASS

- [ ] **Step 6: Checkpoint**: suggested message: `feat: debug CLI (scan, list, set, golden)`

---

### Task 12: Try it on real music (with the user)

No new code. This is the milestone's acceptance check and needs the user, because only they know the correct values.

- [ ] **Step 1:** Ask the user for a folder with 30–50 tracks of mixed genres, including the 17 that had half/double errors, Bruja and Riquiquí.
- [ ] **Step 2:** Run `python -m bpmmonster scan "<folder>"` and note the time per track (target: under 10 s per track on the PC).
- [ ] **Step 3:** Run `python -m bpmmonster list` and `python -m bpmmonster list --checks`, then show the user the output.
- [ ] **Step 4:** The user fills in `tests/golden/expected.csv` (paths relative to that file, or absolute) with the BPM/key they know are right. Run `python -m bpmmonster golden tests/golden/expected.csv` and record the numbers in the milestone notes.
- [ ] **Step 5:** Repeat Step 2 on the Intel Mac (Monterey) to confirm the install and analysis work there.
- [ ] **Step 6:** Decide with the user: is key accuracy good enough, or should Milestone 3 (online lookup) lean harder on online values? Note the decision for the Milestone 2/3 plans.
- [ ] **Step 7: Checkpoint**: the user commits `tests/golden/expected.csv` if they want it in the repo (it contains only paths and values, no audio).

---

## Later milestones (separate plans, written when the previous one is done)

| # | Milestone | Builds on |
|---|---|---|
| 2 | Library UI (PySide6 6.8): sidebar, playlists/folders, track table, detail panel, overrides, warnings | M1 engine; adds `playlists`, `playlist_items`, `folders`, `tags` tables |
| 3 | Online lookup: GetSongBPM client, cache, weak-match suggestions | M1 `Candidate`/`Source.GETSONGBPM`; resolvers unchanged |
| 4 | Scoring: pair score, Best next panel, weights in Settings | M1 `harmony.relation` / `heard_key` |
| 5 | Mix ordering: path search, mix screen, curve chart, locks, export | M4 scores |
| 6 | Streaming sources: Spotify import + search, Apple Music XML, link ☁️ tracks to files | M1 store (`spotify_id`, `apple_id` columns already exist) |
