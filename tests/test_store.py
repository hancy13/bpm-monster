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


def test_tags(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    tid, _ = T.upsert_file_track(conn, FakeInfo(str(tmp_path / "a.wav"), "h1"))
    T.set_tags(conn, tid, ["Latin", " peak ", "latin", ""])
    assert T.get_tags(conn, tid) == ["latin", "peak"]
    T.set_tags(conn, tid, [])
    assert T.get_tags(conn, tid) == []


def test_upsert_meta_track(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    tid, how = T.upsert_meta_track(conn, "spotify", "sp1", "Bruja", "Artist A", 201.5, None)
    assert how == "added"
    again, how2 = T.upsert_meta_track(conn, "spotify", "sp1", "Bruja (Remastered)", "Artist A", 201.5, "Reggaeton")
    assert (again, how2) == (tid, "updated")
    row = T.get_track(conn, tid)
    assert row["path"] is None and row["spotify_id"] == "sp1"
    assert row["title"] == "Bruja (Remastered)" and row["genre"] == "Reggaeton"
    import pytest
    with pytest.raises(ValueError):
        T.upsert_meta_track(conn, "tidal", "x", "t", "a", None, None)
