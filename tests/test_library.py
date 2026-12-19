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
    return c


@pytest.fixture
def ids(conn):
    # sqlite3.Connection can't carry extra attributes, so ids live in their own fixture
    return {r["title"]: r["id"] for r in T.list_tracks(conn)}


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


def test_detail_lists_candidates(conn, ids):
    d = lib.track_detail(conn, ids["Porcelana"])
    assert {c.source for c in d.fields["bpm"].candidates} == {Source.ANALYSIS, Source.GETSONGBPM}
    assert d.fields["bpm"].resolved == "128.00"
    assert "disagreement" in d.fields["bpm"].flags


def test_confirm_makes_it_manual_and_clears_warning(conn, ids):
    tid = ids["Porcelana"]
    lib.confirm_value(conn, tid, "bpm")
    d = lib.track_detail(conn, tid)
    assert d.row.manual == frozenset({"bpm"})
    assert d.fields["bpm"].flags == ()
    assert not d.row.needs_check


def test_use_candidate_and_clear_manual(conn, ids):
    tid = ids["Porcelana"]
    lib.use_candidate(conn, tid, "bpm", Source.ANALYSIS)
    assert lib.track_detail(conn, tid).fields["bpm"].resolved == "88.64"
    lib.clear_manual(conn, tid, "bpm")
    d = lib.track_detail(conn, tid)
    assert d.fields["bpm"].resolved == "128.00"
    assert d.row.manual == frozenset()


def test_use_missing_candidate_raises(conn, ids):
    with pytest.raises(ValueError):
        lib.use_candidate(conn, ids["Hung Up"], "key", Source.GETSONGBPM)


def test_time_signature_and_genre(conn, ids):
    tid = ids["Hung Up"]
    lib.set_time_signature(conn, tid, "3/4")
    lib.set_genre(conn, tid, "  Reggaeton ")
    row = lib.track_detail(conn, tid).row
    assert (row.time_signature, row.genre) == ("3/4", "Reggaeton")
    with pytest.raises(ValueError):
        lib.set_time_signature(conn, tid, "5/4")
