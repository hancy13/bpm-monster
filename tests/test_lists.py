from dataclasses import dataclass

import pytest

from bpmmonster import library as lib
from bpmmonster.store import lists as LS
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
    (tmp_path / "house").mkdir()
    (tmp_path / "pop").mkdir()
    ids = []
    for folder, name in (("house", "A"), ("house", "B"), ("pop", "C")):
        tid, _ = T.upsert_file_track(c, Info(str((tmp_path / folder / f"{name}.wav").resolve()), name, name, "DJ"))
        ids.append(tid)
    c.commit()
    return c, ids, tmp_path


def test_playlists_folders_and_order(conn):
    c, (a, b, cc), _ = conn
    folder = LS.create_list(c, "Sets", "folder")
    pl = LS.create_list(c, "Warmup", "playlist", parent_id=folder)
    assert LS.add_tracks(c, pl, [cc, a, cc]) == 2   # duplicates skipped
    assert LS.list_track_ids(c, pl) == [cc, a]
    LS.remove_tracks(c, pl, [cc])
    assert LS.list_track_ids(c, pl) == [a]
    items = {i.name: i for i in LS.all_lists(c)}
    assert items["Warmup"].parent_id == folder and items["Warmup"].count == 1
    with pytest.raises(ValueError):
        LS.add_tracks(c, folder, [a])
    with pytest.raises(ValueError):
        LS.create_list(c, "x", "playlist", parent_id=pl)
    with pytest.raises(ValueError):
        LS.move_list(c, folder, folder)
    LS.delete_list(c, folder)  # takes its playlists with it, tracks stay
    assert LS.all_lists(c) == []
    assert len(T.list_tracks(c)) == 3


def test_rename_pin_and_view_rows(conn):
    c, (a, b, cc), _ = conn
    mix = LS.create_list(c, "Friday", "mix")
    LS.add_tracks(c, mix, [b, a])
    LS.rename_list(c, mix, "Friday night")
    LS.set_pinned(c, mix, True)
    item = LS.all_lists(c)[0]
    assert (item.name, item.pinned) == ("Friday night", True)
    rows = lib.track_rows(c, view=lib.View("list", mix))
    assert [r.title for r in rows] == ["B", "A"]  # the mix's own order


def test_folder_sources(conn):
    c, (a, b, cc), tmp = conn
    sid = LS.add_source(c, "folder", str(tmp / "house"))
    assert LS.add_source(c, "folder", str(tmp / "house")) == sid
    assert set(LS.source_track_ids(c, sid)) == {a, b}
    assert LS.all_sources(c)[0].count == 2
    assert [r.title for r in lib.track_rows(c, view=lib.View("source", sid))] == ["A", "B"]
    LS.remove_source(c, sid)
    assert LS.all_sources(c) == []


def test_streaming_source_keeps_its_own_order(conn):
    c, (a, b, cc), _ = conn
    sid = LS.add_source(c, "spotify", "playlist:abc", "Steroids")
    LS.set_source_tracks(c, sid, [cc, a])
    assert LS.source_track_ids(c, sid) == [cc, a]
    LS.set_source_meta(c, sid, {"snapshot": "s1"})
    assert LS.source_meta(c, sid) == {"snapshot": "s1"}
    src = LS.all_sources(c)[0]
    assert (src.kind, src.name, src.count) == ("spotify", "Steroids", 2)
    LS.remove_source(c, sid)
    assert LS.source_track_ids(c, sid) == []


def test_rename_source_survives_resync(conn):
    c, _, _ = conn
    sid = LS.add_source(c, "spotify", "playlist:abc", "Steroids")
    LS.rename_source(c, sid, "  Gym  ")
    assert LS.add_source(c, "spotify", "playlist:abc", "Steroids") == sid  # what a re-sync does
    assert LS.all_sources(c)[0].name == "Gym"
    with pytest.raises(ValueError):
        LS.rename_source(c, sid, "   ")


def test_delete_tracks_removes_them_everywhere(conn):
    c, (a, b, cc), _ = conn
    pl = LS.create_list(c, "Set", "playlist")
    LS.add_tracks(c, pl, [a, b])
    sid = LS.add_source(c, "spotify", "playlist:abc", "S")
    LS.set_source_tracks(c, sid, [a, cc])
    T.delete_tracks(c, [a])
    assert T.get_track(c, a) is None
    assert LS.list_track_ids(c, pl) == [b]
    assert LS.source_track_ids(c, sid) == [cc]
