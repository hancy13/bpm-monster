from conftest import click_track
from bpmmonster.lookup.getsongbpm import Hit
from bpmmonster.store import lists as LS
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect
from bpmmonster.ui.jobs import add_songs_job, lookup_job, scan_job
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


def test_add_songs_job_adds_only_the_chosen_files(tmp_path, write_wav):
    write_wav(tmp_path / "music" / "DJ A - One.wav", click_track(120.0, secs=12))
    write_wav(tmp_path / "music" / "DJ B - Two.wav", click_track(125.0, secs=12))
    conn = connect(tmp_path / "lib.sqlite")
    pl = LS.create_list(conn, "Set", "playlist")
    one = str(tmp_path / "music" / "DJ A - One.wav")
    summary = add_songs_job([one], pl, workers=1)(conn, lambda m: None)
    assert summary == "1 added, 1 analysed"
    assert [r["title"] for r in T.list_tracks(conn)] == ["One"]
    assert len(LS.list_track_ids(conn, pl)) == 1
    assert LS.all_sources(conn) == []  # its folder isn't imported

    again = add_songs_job([one], pl, workers=1)(conn, lambda m: None)
    assert again == "0 added, 1 already in your library, 0 analysed"
    assert len(LS.list_track_ids(conn, pl)) == 1


def test_add_songs_job_reports_unreadable_files(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    (tmp_path / "notes.txt").write_text("not music")
    assert add_songs_job([str(tmp_path / "notes.txt")], workers=1)(conn, lambda m: None) == "0 added, 0 analysed"
