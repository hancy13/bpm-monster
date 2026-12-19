# BPM Monster — Milestone 2a: Library UI (track table + detail panel) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Commits:** the user asked for commits to be grouped and pushed by Claude *when they ask*. Don't commit during implementation; report a suggested message at each Checkpoint.

**Goal:** A desktop window (Windows + macOS) where you import a folder, run analysis and online lookup with one click, see every track with BPM/key/energy and warnings, filter to "needs checking", and fix a value in one click: Confirm, Use another source's value, or Edit.

**Scope split:** Milestone 2 is split. **2a (this plan)** = main window, track table, detail panel, background jobs, settings/about. **2b (later plan)** = library sidebar: playlists, folders, imported sources, drag and drop, tags.

**Architecture:** UI-facing logic lives in a Qt-free `library.py` (rows, details, confirm/use/edit actions) so it's unit-tested without a GUI. `ui/` holds thin PySide6 widgets: a `QAbstractTableModel` over `TrackRow`s, a detail panel, and a `QThread` job runner. Background jobs (scan, lookup) open their own SQLite connection, because connections can't cross threads.

**Tech Stack:** existing + `PySide6-Essentials` 6.8.x (Qt 6.8 LTS, supports macOS 12 Monterey and Python 3.13), `pytest-qt` for tests (offscreen platform).

**Spec refs:** [docs/spec.md](../spec.md) §10 (UI), §6 (warnings), §11.

---

## File structure

```
src/bpmmonster/library.py          TrackRow, TrackDetail, track_rows, track_detail, confirm_value,
                                   use_candidate, clear_manual, set_time_signature, set_genre
src/bpmmonster/store/tracks.py     (modify) delete_candidate, set_track_field
src/bpmmonster/lookup/matching.py  (modify) implausible titles can't become suggestions
src/bpmmonster/ui/__init__.py
src/bpmmonster/ui/jobs.py          scan_job, lookup_job (plain functions run in a worker thread)
src/bpmmonster/ui/worker.py        JobRunner: QThread + signals
src/bpmmonster/ui/track_model.py   TrackTableModel (QAbstractTableModel)
src/bpmmonster/ui/detail_panel.py  DetailPanel widget
src/bpmmonster/ui/main_window.py   MainWindow
src/bpmmonster/ui/app.py           run(db_path), main()
src/bpmmonster/cli.py              (modify) `ui` command
pyproject.toml                     (modify) PySide6-Essentials, pytest-qt, gui script
tests/conftest.py                  (modify) QT_QPA_PLATFORM=offscreen
tests/test_library.py, test_matching.py (extend), test_ui_jobs.py, test_track_model.py, test_ui_smoke.py
```

---

### Task 1: Dependencies and offscreen tests

**Files:** Modify `pyproject.toml`, `tests/conftest.py`

- [ ] **Step 1:** In `pyproject.toml` add `"PySide6-Essentials>=6.8,<6.9",` to `dependencies`, change `dev = ["pytest>=8"]` to `dev = ["pytest>=8", "pytest-qt>=4.4"]`, and add below `[project.scripts]`:

```toml
[project.gui-scripts]
bpmmonster-ui = "bpmmonster.ui.app:main"
```

- [ ] **Step 2:** Add at the very top of `tests/conftest.py` (before other imports):

```python
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # UI tests run without a display
```

- [ ] **Step 3:** Install and verify

Run: `.venv/Scripts/python.exe -m pip install -e ".[dev]" -q` then `.venv/Scripts/python.exe -c "from PySide6 import QtCore; print(QtCore.qVersion())"`
Expected: `6.8.x`. Then `.venv/Scripts/python.exe -m pytest -q` → all existing tests PASS.

- [ ] **Step 4: Checkpoint**: suggested message: `chore: add PySide6 and pytest-qt`

---

### Task 2: Stricter suggestions (bug found on real library)

"Swans – Rope" was suggested as "Swans – Your Property" because the artist matched. A suggestion now needs a plausible title too: similarity ≥ 0.75, or one normalised title contains the other (keeps remixes like "Hung Up (Tracy Young Remix)" as suggestions).

**Files:** Modify `src/bpmmonster/lookup/matching.py`; Test: append to `tests/test_matching.py`

- [ ] **Step 1: Append the failing test**

```python
def test_same_artist_different_title_is_not_a_suggestion():
    assert match_score("Rope", "Swans", "Your Property", "Swans") < WEAK
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_matching.py -v`. Expected: the new test FAILS.

- [ ] **Step 3: Implement**: in `matching.py` add the constant below `NO_ARTIST_CAP` and replace `match_score`:

```python
TITLE_PLAUSIBLE = 0.75  # below this, titles must contain one another to be even a suggestion


def match_score(title: str, artist: str, hit_title: str, hit_artist: str) -> float:
    nt, nh = normalize_title(title), normalize_title(hit_title)
    t = _similarity(nt, nh)
    if not normalize_artist(artist):
        score = min(t, NO_ARTIST_CAP)
    else:
        score = 0.6 * t + 0.4 * _similarity(normalize_artist(artist), normalize_artist(hit_artist))
    if t < TITLE_PLAUSIBLE and not (nt and nh and (nt in nh or nh in nt)):
        score = min(score, WEAK - 0.01)
    return score
```

- [ ] **Step 4:** Run `.venv/Scripts/python.exe -m pytest tests/test_matching.py tests/test_lookup_run.py -v`. Expected: all PASS (including the remix-suggestion test).

- [ ] **Step 5: Checkpoint**: suggested message: `fix(lookup): don't suggest same-artist songs with unrelated titles`

---

### Task 3: Store helpers

**Files:** Modify `src/bpmmonster/store/tracks.py` (append); Test: append to `tests/test_store.py`

- [ ] **Step 1: Append the failing tests**

```python
def test_delete_candidate_and_set_field(tmp_path):
    import pytest
    conn = connect(tmp_path / "lib.sqlite")
    tid, _ = T.upsert_file_track(conn, FakeInfo(str(tmp_path / "a.wav"), "h1"))
    T.set_candidate(conn, tid, Candidate("bpm", "120.00", Source.MANUAL, 1.0))
    T.delete_candidate(conn, tid, "bpm", Source.MANUAL)
    assert T.get_candidates(conn, tid) == []
    T.set_track_field(conn, tid, "time_signature", "3/4")
    T.set_track_field(conn, tid, "genre", None)
    row = T.get_track(conn, tid)
    assert (row["time_signature"], row["genre"]) == ("3/4", None)
    with pytest.raises(ValueError):
        T.set_track_field(conn, tid, "path", "x")
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_store.py -v`. Expected: FAIL (`AttributeError: delete_candidate`).

- [ ] **Step 3: Implement** (append to `store/tracks.py`):

```python
EDITABLE_TRACK_FIELDS = {"time_signature", "genre", "allow_hard_cut", "stretch_mode", "title", "artist"}


def delete_candidate(conn: sqlite3.Connection, track_id: int, field: str, source: str) -> None:
    conn.execute("DELETE FROM candidates WHERE track_id = ? AND field = ? AND source = ?", (track_id, field, source))


def set_track_field(conn: sqlite3.Connection, track_id: int, column: str, value) -> None:
    if column not in EDITABLE_TRACK_FIELDS:
        raise ValueError(f"{column!r} can't be edited")
    conn.execute(f"UPDATE tracks SET {column} = ? WHERE id = ?", (value, track_id))
```

- [ ] **Step 4:** Run `.venv/Scripts/python.exe -m pytest tests/test_store.py -v`. Expected: PASS.

- [ ] **Step 5: Checkpoint**: suggested message: `feat(store): delete candidate, edit track fields`

---

### Task 4: Qt-free library operations

**Files:** Create `src/bpmmonster/library.py`; Test: `tests/test_library.py`

"Needs checking" = status not ok, or a flag in `CHECK_FLAGS`. `low_confidence` alone doesn't count (it was on 115 of 231 tracks: noise until more sources exist).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_library.py
from dataclasses import dataclass

import pytest

from bpmmonster import library as lib
from bpmmonster.model.values import Candidate, Source
from bpmmonster.pipeline import resolve_track
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect


@dataclass
class Info:
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None = None
    genre: str | None = None


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "lib.sqlite")
    a, _ = T.upsert_file_track(c, Info(str(tmp_path / "a.wav"), "h1", "Porcelana", "ROSALÍA", genre="Pop"))
    b, _ = T.upsert_file_track(c, Info(str(tmp_path / "b.wav"), "h2", "Hung Up", "Madonna"))
    T.set_candidate(c, a, Candidate("bpm", "88.64", Source.ANALYSIS, 0.7))
    T.set_candidate(c, a, Candidate("bpm", "128.00", Source.GETSONGBPM, 0.8))  # real disagreement
    T.set_candidate(c, a, Candidate("key", "6B", Source.ANALYSIS, 0.6))
    T.set_candidate(c, b, Candidate("bpm", "123.00", Source.ANALYSIS, 0.7))
    T.set_candidate(c, b, Candidate("bpm", "123.00", Source.GETSONGBPM, 0.8))
    resolve_track(c, a)
    resolve_track(c, b)
    c.commit()
    c.ids = {"porcelana": a, "hungup": b}
    return c


def test_rows_and_needs_check(conn):
    rows = {r.title: r for r in lib.track_rows(conn)}
    assert rows["Porcelana"].needs_check
    assert not rows["Hung Up"].needs_check
    assert rows["Hung Up"].bpm == "123.00"
    assert rows["Porcelana"].has_audio


def test_search_and_checks_only(conn):
    assert [r.title for r in lib.track_rows(conn, search="rosal")] == ["Porcelana"]
    assert [r.title for r in lib.track_rows(conn, search="POP")] == ["Porcelana"]  # genre
    assert [r.title for r in lib.track_rows(conn, checks_only=True)] == ["Porcelana"]


def test_detail_lists_candidates(conn):
    d = lib.track_detail(conn, conn.ids["porcelana"])
    assert {c.source for c in d.fields["bpm"].candidates} == {Source.ANALYSIS, Source.GETSONGBPM}
    assert d.fields["bpm"].resolved == "128.00"
    assert "disagreement" in d.fields["bpm"].flags


def test_confirm_makes_it_manual_and_clears_warning(conn):
    tid = conn.ids["porcelana"]
    lib.confirm_value(conn, tid, "bpm")
    d = lib.track_detail(conn, tid)
    assert d.row.manual == frozenset({"bpm"})
    assert d.fields["bpm"].flags == ()
    assert not d.row.needs_check


def test_use_candidate_and_clear_manual(conn):
    tid = conn.ids["porcelana"]
    lib.use_candidate(conn, tid, "bpm", Source.ANALYSIS)
    assert lib.track_detail(conn, tid).fields["bpm"].resolved == "88.64"
    lib.clear_manual(conn, tid, "bpm")
    d = lib.track_detail(conn, tid)
    assert d.fields["bpm"].resolved == "128.00"
    assert d.row.manual == frozenset()


def test_use_missing_candidate_raises(conn):
    with pytest.raises(ValueError):
        lib.use_candidate(conn, conn.ids["hungup"], "key", Source.GETSONGBPM)


def test_time_signature_and_genre(conn):
    tid = conn.ids["hungup"]
    lib.set_time_signature(conn, tid, "3/4")
    lib.set_genre(conn, tid, "  Reggaeton ")
    row = lib.track_detail(conn, tid).row
    assert (row.time_signature, row.genre) == ("3/4", "Reggaeton")
    with pytest.raises(ValueError):
        lib.set_time_signature(conn, tid, "5/4")
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_library.py -v`. Expected: FAIL (`ImportError`).

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/library.py
"""What the UI reads and changes, without any Qt, so it is easy to test."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from bpmmonster.model.values import FIELDS, Candidate, Flag, Source
from bpmmonster.pipeline import resolve_track, set_manual
from bpmmonster.store import lookups as L
from bpmmonster.store import tracks as T

FLAG_LABELS = {
    Flag.HALF_DOUBLE: "½/×2 applied",
    Flag.DISAGREEMENT: "sources disagree",
    Flag.TRIPLET: "2:3 relation",
    Flag.OUTSIDE_GENRE: "outside genre range",
    Flag.LOW_CONFIDENCE: "low confidence",
}
CHECK_FLAGS = {Flag.HALF_DOUBLE, Flag.DISAGREEMENT, Flag.TRIPLET, Flag.OUTSIDE_GENRE}
SOURCE_LABELS = {
    Source.MANUAL: "You",
    Source.ANALYSIS: "Analysis",
    Source.FILE_TAG: "File tag",
    Source.GETSONGBPM: "GetSongBPM",
    Source.SPOTIFY: "Spotify",
}
TIME_SIGNATURES = ("4/4", "3/4")


@dataclass(frozen=True)
class TrackRow:
    id: int
    artist: str
    title: str
    has_audio: bool
    bpm: str | None
    key: str | None
    energy: str | None
    time_signature: str
    genre: str | None
    status: str
    flags: tuple[str, ...]
    manual: frozenset[str]

    @property
    def needs_check(self) -> bool:
        return self.status != "ok" or any(f in CHECK_FLAGS for f in self.flags)


@dataclass(frozen=True)
class FieldDetail:
    field: str
    resolved: str | None
    confidence: float
    flags: tuple[str, ...]
    candidates: list[Candidate]


@dataclass(frozen=True)
class TrackDetail:
    row: TrackRow
    path: str | None
    status_reason: str | None
    fields: dict[str, FieldDetail]
    lookup: L.LookupRecord | None


def _row(conn: sqlite3.Connection, r: sqlite3.Row) -> TrackRow:
    res = T.get_resolved(conn, r["id"])
    cands = T.get_candidates(conn, r["id"])
    flags = tuple(dict.fromkeys(f for v in res.values() for f in v.flags))
    return TrackRow(
        id=r["id"], artist=r["artist"], title=r["title"], has_audio=r["path"] is not None,
        bpm=res["bpm"].value if "bpm" in res else None,
        key=res["key"].value if "key" in res else None,
        energy=res["energy"].value if "energy" in res else None,
        time_signature=r["time_signature"], genre=r["genre"], status=r["status"], flags=flags,
        manual=frozenset(c.field for c in cands if c.source == Source.MANUAL),
    )


def track_rows(conn: sqlite3.Connection, search: str = "", checks_only: bool = False) -> list[TrackRow]:
    needle = search.strip().lower()
    rows = []
    for r in T.list_tracks(conn):
        if needle and needle not in f"{r['artist']} {r['title']} {r['genre'] or ''}".lower():
            continue
        row = _row(conn, r)
        if checks_only and not row.needs_check:
            continue
        rows.append(row)
    return rows


def track_detail(conn: sqlite3.Connection, track_id: int) -> TrackDetail:
    r = T.get_track(conn, track_id)
    if r is None:
        raise ValueError(f"no track with id {track_id}")
    res = T.get_resolved(conn, track_id)
    cands = T.get_candidates(conn, track_id)
    fields = {}
    for f in FIELDS:
        rv = res.get(f)
        fields[f] = FieldDetail(f, rv.value if rv else None, rv.confidence if rv else 0.0,
                                rv.flags if rv else (), [c for c in cands if c.field == f])
    return TrackDetail(_row(conn, r), r["path"], r["status_reason"], fields,
                       L.get_lookup(conn, track_id, Source.GETSONGBPM))


def confirm_value(conn: sqlite3.Connection, track_id: int, field: str) -> None:
    rv = T.get_resolved(conn, track_id).get(field)
    if rv is None or rv.value is None:
        raise ValueError(f"track {track_id} has no {field} to confirm")
    set_manual(conn, track_id, field, rv.value)


def use_candidate(conn: sqlite3.Connection, track_id: int, field: str, source: str) -> None:
    match = [c for c in T.get_candidates(conn, track_id, field) if c.source == source]
    if not match:
        raise ValueError(f"track {track_id} has no {field} from {source}")
    set_manual(conn, track_id, field, match[0].value)


def clear_manual(conn: sqlite3.Connection, track_id: int, field: str) -> None:
    with conn:
        T.delete_candidate(conn, track_id, field, Source.MANUAL)
        resolve_track(conn, track_id)


def set_time_signature(conn: sqlite3.Connection, track_id: int, value: str) -> None:
    if value not in TIME_SIGNATURES:
        raise ValueError(f"time signature must be one of {TIME_SIGNATURES}")
    with conn:
        T.set_track_field(conn, track_id, "time_signature", value)


def set_genre(conn: sqlite3.Connection, track_id: int, genre: str) -> None:
    with conn:
        T.set_track_field(conn, track_id, "genre", genre.strip() or None)
        resolve_track(conn, track_id)  # genre changes the half/double decision
```

- [ ] **Step 4:** Run `.venv/Scripts/python.exe -m pytest tests/test_library.py -v`. Expected: all PASS.

- [ ] **Step 5: Checkpoint**: suggested message: `feat: Qt-free library operations for the UI`

---

### Task 5: Background jobs

**Files:** Create `src/bpmmonster/ui/__init__.py` (empty), `src/bpmmonster/ui/jobs.py`, `src/bpmmonster/ui/worker.py`; Test: `tests/test_ui_jobs.py`

A job is a plain function `(conn, progress) -> summary str`, so it's testable without threads. `JobRunner` runs one in a `QThread` with its own connection.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_ui_jobs.py
from conftest import click_track
from bpmmonster.lookup.getsongbpm import Hit
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect
from bpmmonster.ui.jobs import lookup_job, scan_job
from bpmmonster.ui.worker import JobRunner


def test_scan_job(tmp_path, write_wav):
    write_wav(tmp_path / "music" / "DJ A - Clicks.wav", click_track(120.0, secs=12))
    conn = connect(tmp_path / "lib.sqlite")
    msgs = []
    summary = scan_job(tmp_path / "music", workers=1)(conn, msgs.append)
    assert "1 added" in summary and "1 analysed" in summary
    assert any("Clicks" in m for m in msgs)


class FakeClient:
    def search(self, title, artist):
        return [Hit("1", title, artist, 120.0, "Am")]


def test_lookup_job(tmp_path, write_wav):
    write_wav(tmp_path / "music" / "DJ A - Clicks.wav", click_track(120.0, secs=12))
    conn = connect(tmp_path / "lib.sqlite")
    scan_job(tmp_path / "music", workers=1)(conn, lambda m: None)
    summary = lookup_job(FakeClient())(conn, lambda m: None)
    assert "1 matched" in summary


def test_job_runner_reports_result(tmp_path, qtbot):
    db = tmp_path / "lib.sqlite"
    connect(db).close()
    runner = JobRunner(db, lambda conn, progress: (progress("working"), "done")[1])
    with qtbot.waitSignal(runner.finished, timeout=5000) as blocker:
        runner.start()
    runner.wait()  # let the thread finish before the test tears down
    assert blocker.args == ["done"]


def test_job_runner_reports_errors(tmp_path, qtbot):
    db = tmp_path / "lib.sqlite"
    connect(db).close()

    def boom(conn, progress):
        raise RuntimeError("nope")

    runner = JobRunner(db, boom)
    with qtbot.waitSignal(runner.failed, timeout=5000) as blocker:
        runner.start()
    runner.wait()
    assert "nope" in blocker.args[0]
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_ui_jobs.py -v`. Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `jobs.py`**

```python
# src/bpmmonster/ui/jobs.py
"""Long-running work for the UI: plain functions (conn, progress) -> summary."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

from bpmmonster.lookup.getsongbpm import ATTRIBUTION
from bpmmonster.lookup.run import SearchClient, lookup_pending
from bpmmonster.pipeline import analyze_pending, import_folder

Progress = Callable[[str], None]
Job = Callable[[sqlite3.Connection, Progress], str]


def scan_job(folder: str | Path, workers: int | None = None) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        progress(f"Scanning {folder}…")
        rep = import_folder(conn, folder)
        done = 0

        def on_result(r):
            nonlocal done
            done += 1
            name = Path(r.path).name
            progress(f"Analysed {done}: {name}" + (f" (failed: {r.error})" if r.error else ""))

        results = analyze_pending(conn, workers=workers, on_result=on_result)
        return (f"{rep.added} added, {rep.updated} updated, {rep.relinked} relinked, "
                f"{rep.missing} missing, {len(results)} analysed")
    return run


def lookup_job(client: SearchClient) -> Job:
    def run(conn: sqlite3.Connection, progress: Progress) -> str:
        count = 0

        def on_result(row, rec):
            nonlocal count
            count += 1
            progress(f"Online lookup {count}: {row['artist']} - {row['title']} ({rec.status})")

        rep = lookup_pending(conn, client, on_result=on_result)
        return (f"{rep.matched} matched, {rep.suggested} suggestions, {rep.no_match} not found, "
                f"{rep.errors} errors. {ATTRIBUTION}")
    return run
```

- [ ] **Step 4: Implement `worker.py`**

```python
# src/bpmmonster/ui/worker.py
"""Run a job in a background thread with its own SQLite connection."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal

from bpmmonster.store.db import connect
from bpmmonster.ui.jobs import Job


class _Worker(QObject):
    progress = Signal(str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, db_path: Path, job: Job):
        super().__init__()
        self.db_path = db_path
        self.job = job

    def run(self) -> None:
        conn = connect(self.db_path)
        try:
            self.finished.emit(self.job(conn, self.progress.emit))
        except Exception as exc:  # shown to the user, never crashes the window
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            conn.close()


class JobRunner(QObject):
    progress = Signal(str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, db_path: Path, job: Job):
        super().__init__()
        self._thread = QThread()
        self._worker = _Worker(Path(db_path), job)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self.progress)
        self._worker.finished.connect(self.finished)
        self._worker.failed.connect(self.failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)

    def start(self) -> None:
        self._thread.start()

    def is_running(self) -> bool:
        return self._thread.isRunning()

    def wait(self) -> None:
        self._thread.quit()
        self._thread.wait()
```

- [ ] **Step 5:** Run `.venv/Scripts/python.exe -m pytest tests/test_ui_jobs.py -v`. Expected: all PASS.

- [ ] **Step 6: Checkpoint**: suggested message: `feat(ui): background jobs for scan and lookup`

---

### Task 6: Track table model

**Files:** Create `src/bpmmonster/ui/track_model.py`; Test: `tests/test_track_model.py`

Columns: source badge (♪ = has audio, ☁ = metadata only), Artist, Title, BPM, Key, Energy, Time, Check. A manual value shows "✓" after it. Rows that need checking get an amber background. `SORT_ROLE` gives numbers for BPM/Energy so sorting is numeric.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_track_model.py
from PySide6.QtCore import Qt

from bpmmonster.library import TrackRow
from bpmmonster.ui.track_model import COLUMNS, ID_ROLE, SORT_ROLE, TrackTableModel


def row(**kw):
    base = dict(id=1, artist="Madonna", title="Hung Up", has_audio=True, bpm="123.00", key="10A",
                energy="7.0", time_signature="4/4", genre=None, status="ok", flags=(), manual=frozenset())
    base.update(kw)
    return TrackRow(**base)


def test_display_and_roles(qtbot):
    m = TrackTableModel()
    m.set_rows([row(), row(id=2, title="Bruja", has_audio=False, bpm=None, time_signature="3/4",
                        flags=("disagreement",), manual=frozenset({"key"}))])
    assert m.rowCount() == 2 and m.columnCount() == len(COLUMNS)
    col = {name: i for i, name in enumerate(COLUMNS)}
    assert m.data(m.index(0, col["BPM"])) == "123.0"
    assert m.data(m.index(0, col[""])) == "♪"
    assert m.data(m.index(1, col[""])) == "☁"
    assert m.data(m.index(1, col["BPM"])) == "–"
    assert m.data(m.index(1, col["Key"])) == "10A ✓"
    assert m.data(m.index(1, col["Check"])) == "sources disagree"
    assert m.data(m.index(1, col["Time"])) == "3/4"
    assert m.data(m.index(1, 0), ID_ROLE) == 2
    assert m.data(m.index(0, col["BPM"]), SORT_ROLE) == 123.0
    assert m.data(m.index(1, 0), Qt.BackgroundRole) is not None
    assert m.data(m.index(0, 0), Qt.BackgroundRole) is None
    assert m.headerData(col["BPM"], Qt.Horizontal) == "BPM"


def test_row_of_id(qtbot):
    m = TrackTableModel()
    m.set_rows([row(id=5), row(id=9)])
    assert m.row_of_id(9) == 1
    assert m.row_of_id(42) is None
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_track_model.py -v`. Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/ui/track_model.py
"""Table model: one row per track."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor

from bpmmonster.library import FLAG_LABELS, CHECK_FLAGS, TrackRow

COLUMNS = ("", "Artist", "Title", "BPM", "Key", "Energy", "Time", "Check")
ID_ROLE = Qt.UserRole + 1
SORT_ROLE = Qt.UserRole + 2
CHECK_COLOR = QColor(255, 214, 102, 90)  # translucent amber, readable in light and dark themes


def _check_text(r: TrackRow) -> str:
    parts = [] if r.status == "ok" else [r.status]
    parts += [FLAG_LABELS.get(f, f) for f in r.flags if f in CHECK_FLAGS]
    return ", ".join(parts)


class TrackTableModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self._rows: list[TrackRow] = []

    def set_rows(self, rows: list[TrackRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def row_at(self, i: int) -> TrackRow:
        return self._rows[i]

    def row_of_id(self, track_id: int) -> int | None:
        return next((i for i, r in enumerate(self._rows) if r.id == track_id), None)

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self._rows[index.row()]
        name = COLUMNS[index.column()]
        if role == ID_ROLE:
            return r.id
        if role == Qt.BackgroundRole:
            return CHECK_COLOR if r.needs_check else None
        if role == Qt.ToolTipRole and name == "Check":
            return "\n".join(FLAG_LABELS.get(f, f) for f in r.flags) or None
        if role == SORT_ROLE:
            if name in ("BPM", "Energy"):
                v = r.bpm if name == "BPM" else r.energy
                return float(v) if v else -1.0
            return self.data(index, Qt.DisplayRole)
        if role != Qt.DisplayRole:
            return None
        if name == "":
            return "♪" if r.has_audio else "☁"
        if name == "Artist":
            return r.artist
        if name == "Title":
            return r.title
        if name == "BPM":
            return self._mark(f"{float(r.bpm):.1f}" if r.bpm else None, "bpm", r)
        if name == "Key":
            return self._mark(r.key, "key", r)
        if name == "Energy":
            return self._mark(f"{float(r.energy):.0f}" if r.energy else None, "energy", r)
        if name == "Time":
            return r.time_signature
        return _check_text(r)

    @staticmethod
    def _mark(text: str | None, field: str, r: TrackRow) -> str:
        if text is None:
            return "–"
        return f"{text} ✓" if field in r.manual else text
```

- [ ] **Step 4:** Run `.venv/Scripts/python.exe -m pytest tests/test_track_model.py -v`. Expected: PASS.

- [ ] **Step 5: Checkpoint**: suggested message: `feat(ui): track table model`

---

### Task 7: Detail panel

**Files:** Create `src/bpmmonster/ui/detail_panel.py`

Shown on the right for the selected track. Per field (BPM, Key, Energy): the chosen value, confidence and warning text; a small table of candidates (Source · Value · Confidence); buttons **Confirm**, **Use selected**, **Edit…**, **Clear my value**. Below: time signature (4/4 / 3/4) and genre. Every action calls `library` and then emits `changed(track_id)`. It's tested through the smoke test in Task 8.

- [ ] **Step 1: Implement**

```python
# src/bpmmonster/ui/detail_panel.py
"""Right-hand panel: every candidate for the selected track, and one-click fixes."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget, QAbstractItemView, QHeaderView)

from bpmmonster import library as lib

FIELD_TITLES = {"bpm": "BPM", "key": "Key", "energy": "Energy (1–10)"}


class FieldBox(QGroupBox):
    def __init__(self, field: str, panel: "DetailPanel"):
        super().__init__(FIELD_TITLES[field])
        self.field = field
        self.value_label = QLabel("–")
        self.value_label.setStyleSheet("font-size: 18px; font-weight: 600;")
        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Source", "Value", "Confidence"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setMaximumHeight(110)
        self.sources: list[str] = []
        buttons = QHBoxLayout()
        for text, slot in (("Confirm", lambda: panel.confirm(field)),
                           ("Use selected", lambda: panel.use_selected(field)),
                           ("Edit…", lambda: panel.edit(field)),
                           ("Clear my value", lambda: panel.clear(field))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            buttons.addWidget(b)
        layout = QVBoxLayout(self)
        layout.addWidget(self.value_label)
        layout.addWidget(self.info_label)
        layout.addWidget(self.table)
        layout.addLayout(buttons)

    def show_field(self, fd: lib.FieldDetail, is_manual: bool) -> None:
        self.value_label.setText((fd.resolved or "–") + ("  ✓ yours" if is_manual else ""))
        warnings = ", ".join(lib.FLAG_LABELS.get(f, f) for f in fd.flags)
        self.info_label.setText(f"confidence {fd.confidence:.0%}" + (f" · {warnings}" if warnings else ""))
        self.sources = [c.source for c in fd.candidates]
        self.table.setRowCount(len(fd.candidates))
        for i, c in enumerate(fd.candidates):
            for j, text in enumerate((lib.SOURCE_LABELS.get(c.source, c.source), c.value, f"{c.confidence:.0%}")):
                self.table.setItem(i, j, QTableWidgetItem(text))

    def selected_source(self) -> str | None:
        rows = self.table.selectionModel().selectedRows()
        return self.sources[rows[0].row()] if rows else None


class DetailPanel(QWidget):
    changed = Signal(int)

    def __init__(self, conn: sqlite3.Connection):
        super().__init__()
        self.conn = conn
        self.track_id: int | None = None
        self.title_label = QLabel("Select a track")
        self.title_label.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.title_label.setWordWrap(True)
        self.sub_label = QLabel("")
        self.sub_label.setWordWrap(True)
        self.boxes = {f: FieldBox(f, self) for f in ("bpm", "key", "energy")}
        self.bpm_box, self.key_box, self.energy_box = self.boxes["bpm"], self.boxes["key"], self.boxes["energy"]
        self.time_combo = QComboBox()
        self.time_combo.addItems(lib.TIME_SIGNATURES)
        self.time_combo.activated.connect(lambda _: self._act(
            lambda: lib.set_time_signature(self.conn, self.track_id, self.time_combo.currentText())))
        self.genre_edit = QLineEdit()
        self.genre_edit.setPlaceholderText("Reggaeton")
        self.genre_edit.editingFinished.connect(self._genre_edited)
        form = QFormLayout()
        form.addRow("Time signature", self.time_combo)
        form.addRow("Genre", self.genre_edit)
        layout = QVBoxLayout(self)
        layout.addWidget(self.title_label)
        layout.addWidget(self.sub_label)
        for b in self.boxes.values():
            layout.addWidget(b)
        layout.addLayout(form)
        layout.addStretch(1)
        self.setEnabled(False)

    def show_track(self, track_id: int | None) -> None:
        self.track_id = track_id
        if track_id is None:
            self.setEnabled(False)
            self.title_label.setText("Select a track")
            return
        d = lib.track_detail(self.conn, track_id)
        self.setEnabled(True)
        r = d.row
        self.title_label.setText(f"{r.artist} – {r.title}" if r.artist else r.title)
        source = "has audio" if r.has_audio else "metadata only"
        extra = f" · {r.status}: {d.status_reason}" if r.status != "ok" else ""
        online = f" · online: {d.lookup.status}" if d.lookup else ""
        self.sub_label.setText(f"{source}{extra}{online}\n{d.path or ''}")
        for f, box in self.boxes.items():
            box.show_field(d.fields[f], f in r.manual)
        self.time_combo.setCurrentText(r.time_signature)
        self.genre_edit.setText(r.genre or "")

    def _act(self, action) -> None:
        if self.track_id is None:
            return
        try:
            action()
        except ValueError as exc:
            QMessageBox.warning(self, "BPM Monster", str(exc))
            return
        tid = self.track_id
        self.show_track(tid)
        self.changed.emit(tid)

    def confirm(self, field: str) -> None:
        self._act(lambda: lib.confirm_value(self.conn, self.track_id, field))

    def use_selected(self, field: str) -> None:
        source = self.boxes[field].selected_source()
        if source is None:
            QMessageBox.information(self, "BPM Monster", "Select a row in the table first.")
            return
        self._act(lambda: lib.use_candidate(self.conn, self.track_id, field, source))

    def edit(self, field: str) -> None:
        current = self.boxes[field].value_label.text().split()[0]
        text, ok = QInputDialog.getText(self, "BPM Monster", f"New {FIELD_TITLES[field]}:", text=current)
        if ok and text.strip():
            self._act(lambda: lib.set_manual(self.conn, self.track_id, field, text.strip()))

    def clear(self, field: str) -> None:
        self._act(lambda: lib.clear_manual(self.conn, self.track_id, field))

    def _genre_edited(self) -> None:
        if self.track_id is None:
            return
        current = lib.track_detail(self.conn, self.track_id).row.genre or ""
        if self.genre_edit.text().strip() != current:
            self._act(lambda: lib.set_genre(self.conn, self.track_id, self.genre_edit.text()))
```

Note: `lib.set_manual` is the pipeline function re-exported through `library`'s import (`from bpmmonster.pipeline import resolve_track, set_manual`).

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -c "import bpmmonster.ui.detail_panel"`. Expected: no error.

- [ ] **Step 3: Checkpoint**: suggested message: `feat(ui): detail panel with one-click fixes`

---

### Task 8: Main window, app entry and smoke test

**Files:** Create `src/bpmmonster/ui/main_window.py`, `src/bpmmonster/ui/app.py`; Modify `src/bpmmonster/cli.py`; Test: `tests/test_ui_smoke.py`

- [ ] **Step 1: Write the failing smoke test**

```python
# tests/test_ui_smoke.py
from dataclasses import dataclass

from bpmmonster import library as lib
from bpmmonster.model.values import Candidate, Source
from bpmmonster.pipeline import resolve_track
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect
from bpmmonster.ui.main_window import MainWindow


@dataclass
class Info:
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None = None
    genre: str | None = None


def make_db(tmp_path):
    db = tmp_path / "lib.sqlite"
    conn = connect(db)
    a, _ = T.upsert_file_track(conn, Info(str(tmp_path / "a.wav"), "h1", "Track One", "DJ A", genre="Reggaeton"))
    b, _ = T.upsert_file_track(conn, Info(str(tmp_path / "b.wav"), "h2", "Track Two", "DJ B"))
    T.set_candidate(conn, a, Candidate("bpm", "184.10", Source.ANALYSIS, 0.62))  # → halved to 92.05, flagged
    T.set_candidate(conn, b, Candidate("bpm", "124.00", Source.ANALYSIS, 0.7))
    resolve_track(conn, a)
    resolve_track(conn, b)
    conn.commit()
    conn.close()
    return db, a


def test_window_lists_filters_and_fixes(tmp_path, qtbot):
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    assert win.proxy.rowCount() == 2

    win.search.setText("track one")
    assert win.proxy.rowCount() == 1
    win.search.setText("")

    win.checks_only.setChecked(True)
    assert win.proxy.rowCount() == 1  # only the halved track needs checking

    win.select_track(a)
    assert win.detail.track_id == a
    assert win.detail.bpm_box.value_label.text().startswith("92.05")

    win.detail.confirm("bpm")
    assert lib.track_detail(win.conn, a).row.manual == frozenset({"bpm"})
    assert win.proxy.rowCount() == 0  # confirmed → no longer needs checking
    win.close()
```

- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/test_ui_smoke.py -v`. Expected: FAIL (`ModuleNotFoundError`).

- [ ] **Step 3: Implement `main_window.py`**

```python
# src/bpmmonster/ui/main_window.py
"""Main window: toolbar, track table, detail panel, status bar."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QFileDialog, QHeaderView, QInputDialog,
                               QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QSplitter,
                               QTableView, QToolBar)

from bpmmonster import library as lib
from bpmmonster import settings
from bpmmonster.lookup.getsongbpm import ATTRIBUTION, GetSongBPM
from bpmmonster.store.db import connect
from bpmmonster.ui.detail_panel import DetailPanel
from bpmmonster.ui.jobs import lookup_job, scan_job
from bpmmonster.ui.track_model import ID_ROLE, SORT_ROLE, TrackTableModel
from bpmmonster.ui.worker import JobRunner


class MainWindow(QMainWindow):
    def __init__(self, db_path: str | Path):
        super().__init__()
        self.db_path = Path(db_path)
        self.conn = connect(self.db_path)
        self.runner: JobRunner | None = None
        self.setWindowTitle("BPM Monster")

        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)
        self.act_import = tb.addAction("Import folder…", self.import_folder)
        self.act_lookup = tb.addAction("Online lookup", self.online_lookup)
        tb.addSeparator()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search artist, title, genre")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(320)
        self.search.textChanged.connect(lambda _: self.refresh())
        tb.addWidget(self.search)
        self.checks_only = QCheckBox("Needs checking only")
        self.checks_only.toggled.connect(lambda _: self.refresh())
        tb.addWidget(self.checks_only)
        tb.addSeparator()
        tb.addAction("Settings…", self.open_settings)
        tb.addAction("About", self.about)

        self.model = TrackTableModel()
        self.proxy = QSortFilterProxyModel()
        self.proxy.setSourceModel(self.model)
        self.proxy.setSortRole(SORT_ROLE)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)

        self.detail = DetailPanel(self.conn)
        self.detail.changed.connect(self._track_changed)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.table)
        split.addWidget(self.detail)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        self.setCentralWidget(split)

        self.status_label = QLabel("")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.hide()
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.progress)
        self.refresh()
        widths = (28, 200, 260, 70, 60, 60, 50)
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)

    # --- data -------------------------------------------------------------
    def refresh(self, keep_id: int | None = None) -> None:
        keep_id = keep_id if keep_id is not None else self.detail.track_id
        rows = lib.track_rows(self.conn, self.search.text(), self.checks_only.isChecked())
        self.model.set_rows(rows)
        checks = sum(r.needs_check for r in rows)
        self.status_label.setText(f"{len(rows)} tracks · {checks} need checking")
        if keep_id is not None and self.model.row_of_id(keep_id) is not None:
            self.select_track(keep_id)

    def select_track(self, track_id: int) -> None:
        src_row = self.model.row_of_id(track_id)
        if src_row is None:
            return
        idx = self.proxy.mapFromSource(self.model.index(src_row, 0))
        self.table.selectRow(idx.row())
        self.table.scrollTo(idx)
        self.detail.show_track(track_id)

    def _selection_changed(self, *_):
        rows = self.table.selectionModel().selectedRows()
        if rows:
            self.detail.show_track(self.proxy.data(rows[0], ID_ROLE))

    def _track_changed(self, track_id: int) -> None:
        self.refresh(keep_id=track_id)

    # --- jobs -------------------------------------------------------------
    def _run(self, job, label: str) -> None:
        if self.runner and self.runner.is_running():
            QMessageBox.information(self, "BPM Monster", "Another job is still running.")
            return
        self.act_import.setEnabled(False)
        self.act_lookup.setEnabled(False)
        self.progress.show()
        self.status_label.setText(label)
        self.runner = JobRunner(self.db_path, job)
        self.runner.progress.connect(self.status_label.setText)
        self.runner.finished.connect(lambda msg: self._job_done(msg, ok=True))
        self.runner.failed.connect(lambda msg: self._job_done(msg, ok=False))
        self.runner.start()

    def _job_done(self, msg: str, ok: bool) -> None:
        self.progress.hide()
        self.act_import.setEnabled(True)
        self.act_lookup.setEnabled(True)
        self.refresh()
        if ok:
            self.statusBar().showMessage(msg, 15000)
        else:
            QMessageBox.warning(self, "BPM Monster", f"The job stopped: {msg}")

    def import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a music folder")
        if folder:
            self._run(scan_job(folder), f"Scanning {folder}…")

    def online_lookup(self) -> None:
        key = settings.getsongbpm_key()
        if not key:
            self.open_settings()
            key = settings.getsongbpm_key()
            if not key:
                return
        self._run(lookup_job(GetSongBPM(key)), "Looking up tracks online…")

    # --- dialogs ----------------------------------------------------------
    def open_settings(self) -> None:
        key, ok = QInputDialog.getText(
            self, "Settings", "GetSongBPM API key (free at getsongbpm.com/api):",
            QLineEdit.Password, settings.getsongbpm_key() or "")
        if ok and key.strip():
            settings.set_getsongbpm_key(key)
            self.statusBar().showMessage("API key saved", 5000)

    def about(self) -> None:
        QMessageBox.about(self, "About BPM Monster",
                          "BPM Monster: BPM, key and energy for your DJ library, "
                          f"with sources and confidence.\n\n{ATTRIBUTION}")

    def closeEvent(self, event) -> None:
        if self.runner and self.runner.is_running():
            self.runner.wait()
        self.conn.close()
        super().closeEvent(event)
```

- [ ] **Step 4: Implement `app.py`**

```python
# src/bpmmonster/ui/app.py
"""Start the desktop app."""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from bpmmonster.store.backup import backup_db
from bpmmonster.ui.main_window import MainWindow


def run(db_path: Path) -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("BPM Monster")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    backup_db(db_path)
    win = MainWindow(db_path)
    win.resize(1320, 800)
    win.show()
    return app.exec()


def main() -> int:
    from bpmmonster.cli import default_db_path
    return run(default_db_path())


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: Add the `ui` CLI command.** In `src/bpmmonster/cli.py`, in `main()`, right after `args = p.parse_args(argv)` and the stdout/stderr reconfigure loop, insert:

```python
    if args.cmd == "ui":
        from bpmmonster.ui.app import run
        return run(args.db or default_db_path())
```

and register the parser next to the others:

```python
    sub.add_parser("ui", help="open the desktop app")
```

- [ ] **Step 6:** Run `.venv/Scripts/python.exe -m pytest -q`. Expected: all PASS.

- [ ] **Step 7: Checkpoint**: suggested message: `feat(ui): main window and app entry`

---

### Task 9: Try it (with the user)

- [ ] **Step 1:** Launch: `.venv\Scripts\python.exe -m bpmmonster ui`. The library already holds the 231 scanned tracks.
- [ ] **Step 2:** Check: the table lists the tracks; "Needs checking only" shows the flagged ones; selecting a track shows candidates; Confirm, Use selected and Edit work and the row updates; search works; sorting by BPM is numeric; Import folder and Online lookup run with the progress bar and the window stays responsive.
- [ ] **Step 3:** Ask the user for feedback on layout and wording; note follow-ups for 2b.
- [ ] **Step 4: Checkpoint**: report; the user decides when to commit and push.
