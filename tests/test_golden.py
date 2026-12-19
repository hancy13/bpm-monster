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
