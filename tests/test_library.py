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


def test_explain_and_bpm_mark(tmp_path):
    c = connect(tmp_path / "x.sqlite")
    tid, _ = T.upsert_file_track(c, Info(str(tmp_path / "r.wav"), "h9", "Two", "B", genre="Reggaeton"))
    T.set_candidate(c, tid, Candidate("bpm", "184.10", Source.ANALYSIS, 0.62))
    T.set_candidate(c, tid, Candidate("bpm", "92.00", Source.GETSONGBPM, 0.8))
    resolve_track(c, tid)
    d = lib.track_detail(c, tid)
    assert d.row.bpm_mark == "½"
    text = lib.explain(d, "bpm")
    assert text.startswith("Halved 184.1 to 92") and "reggaeton" in text and "matches online" in text


def test_best_next_prefers_compatible_keys(tmp_path):
    from bpmmonster.harmony.scoring import Weights
    c = connect(tmp_path / "y.sqlite")
    ids = {}
    for name, bpm, key, ts in (("me", "124", "8A", "4/4"), ("adj", "125", "9A", "4/4"),
                               ("clash", "124", "3B", "4/4"), ("far", "150", "8A", "4/4"),
                               ("waltz", "124", "8A", "3/4")):
        tid, _ = T.upsert_file_track(c, Info(str(tmp_path / f"{name}.wav"), name, name, "X"))
        T.set_candidate(c, tid, Candidate("bpm", bpm, Source.MANUAL, 1.0))
        T.set_candidate(c, tid, Candidate("key", key, Source.MANUAL, 1.0))
        resolve_track(c, tid)
        ids[name] = tid
    lib.set_time_signature(c, ids["waltz"], "3/4")
    nxt = lib.best_next(c, ids["me"], weights=Weights(), pitch=False)
    assert [n.row.title for n in nxt] == ["adj", "clash", "waltz"]
    assert nxt[-1].score.blocked
    lib.set_allow_hard_cut(c, ids["waltz"], True)
    nxt = lib.best_next(c, ids["me"], weights=Weights(), pitch=False)
    assert nxt[0].row.title == "waltz"  # same key, same tempo, now allowed


def test_tags_edit_and_search(conn, ids):
    lib.set_tags(conn, ids["Hung Up"], "Disco, peak time ,disco")
    row = lib.track_detail(conn, ids["Hung Up"]).row
    assert row.tags == ("disco", "peak time")
    assert [r.title for r in lib.track_rows(conn, search="peak")] == ["Hung Up"]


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


def test_build_mix_skips_duplicate_songs(tmp_path):
    from bpmmonster.store import lists as LS
    from bpmmonster.store import mixes as M
    c = connect(tmp_path / "d.sqlite")
    ids = []
    for i, (title, bpm) in enumerate((("Rumba", 100), ("Rumba", 101), ("rumba ", 102), ("Other", 110))):
        tid, _ = T.upsert_file_track(c, Info(str(tmp_path / f"{i}.wav"), f"d{i}", title, "X"))
        T.set_candidate(c, tid, Candidate("bpm", str(bpm), Source.MANUAL, 1.0))
        resolve_track(c, tid)
        ids.append(tid)
    mix = LS.create_list(c, "M", "mix")
    lib.build_mix(c, mix, M.MixSettings(100, 110, 4, pool="all"), budget_s=0.1)
    titles = [lib.track_detail(c, t).row.title.strip().lower() for t in LS.list_track_ids(c, mix)]
    assert sorted(titles) == ["other", "rumba"]
