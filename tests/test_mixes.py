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
