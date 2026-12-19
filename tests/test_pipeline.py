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
