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
