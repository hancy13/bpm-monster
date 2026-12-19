# tests/test_cli_lookup.py
from bpmmonster import settings
from bpmmonster.cli import main


def test_lookup_without_key_explains(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "settings.json"))
    monkeypatch.delenv(settings.ENV_KEY, raising=False)
    assert main(["--db", str(tmp_path / "lib.sqlite"), "lookup"]) == 2
    err = capsys.readouterr().err
    assert "set-key" in err and "getsongbpm.com/api" in err


def test_set_key_stores_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "settings.json"))
    monkeypatch.delenv(settings.ENV_KEY, raising=False)
    assert main(["--db", str(tmp_path / "lib.sqlite"), "set-key", "abc"]) == 0
    assert settings.getsongbpm_key() == "abc"
    assert "abc" not in capsys.readouterr().out  # never echo the key


def test_suggestions_and_accept_errors(tmp_path, capsys):
    db = str(tmp_path / "lib.sqlite")
    assert main(["--db", db, "suggestions"]) == 0
    assert "no suggestions" in capsys.readouterr().out
    assert main(["--db", db, "accept", "99"]) == 2
