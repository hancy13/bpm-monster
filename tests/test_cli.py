# tests/test_cli.py
from conftest import click_track
from bpmmonster.cli import main


def test_scan_list_set_golden(tmp_path, write_wav, capsys):
    music = tmp_path / "music"
    write_wav(music / "DJ A - Clicks.wav", click_track(120.0, secs=12))
    db = str(tmp_path / "lib.sqlite")

    assert main(["--db", db, "scan", str(music), "--workers", "1"]) == 0
    out = capsys.readouterr().out
    assert "1 added" in out

    assert main(["--db", db, "list"]) == 0
    out = capsys.readouterr().out
    assert "DJ A - Clicks" in out

    assert main(["--db", db, "set", "1", "bpm", "121"]) == 0
    assert main(["--db", db, "list"]) == 0
    assert "121.00" in capsys.readouterr().out

    assert main(["--db", db, "set", "1", "key", "nonsense"]) == 2
    assert "can't read key" in capsys.readouterr().err

    csv = music / "expected.csv"
    csv.write_text("path,bpm,key\nDJ A - Clicks.wav,121,\n", encoding="utf-8")
    assert main(["--db", db, "golden", str(csv)]) == 0
    assert "BPM 1/1" in capsys.readouterr().out
