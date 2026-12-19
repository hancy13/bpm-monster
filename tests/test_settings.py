from bpmmonster import settings


def test_key_roundtrip_via_file(tmp_path, monkeypatch):
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "settings.json"))
    monkeypatch.delenv(settings.ENV_KEY, raising=False)
    assert settings.getsongbpm_key() is None
    settings.set_getsongbpm_key("  abc123  ")
    assert settings.getsongbpm_key() == "abc123"
    assert (tmp_path / "settings.json").exists()


def test_env_var_wins(tmp_path, monkeypatch):
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "settings.json"))
    settings.set_getsongbpm_key("from-file")
    monkeypatch.setenv(settings.ENV_KEY, "from-env")
    assert settings.getsongbpm_key() == "from-env"


def test_other_settings_are_kept(tmp_path, monkeypatch):
    p = tmp_path / "settings.json"
    monkeypatch.setenv(settings.ENV_SETTINGS, str(p))
    settings.save({"other": 1})
    settings.set_getsongbpm_key("k")
    assert settings.load() == {"other": 1, "getsongbpm_api_key": "k"}


def test_weights_and_stretch_mode(tmp_path, monkeypatch):
    from bpmmonster import settings
    from bpmmonster.harmony.scoring import Weights
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "s.json"))
    assert settings.weights() == Weights()
    assert settings.stretch_mode() == "pitch"
    settings.set_weights(Weights(key=50, bpm=30, energy=10, tags=10))
    settings.set_stretch_mode("keylock")
    assert settings.weights().key == 50
    assert settings.stretch_mode() == "keylock"
    import pytest
    with pytest.raises(ValueError):
        settings.set_stretch_mode("warp")


def test_spotify_settings(tmp_path, monkeypatch):
    from bpmmonster import settings
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "s.json"))
    assert settings.spotify_client_id() is None and settings.spotify_tokens() is None
    settings.set_spotify_client_id(" cid ")
    settings.set_spotify_tokens({"access_token": "A", "refresh_token": "R", "expires_at": 1})
    assert settings.spotify_client_id() == "cid"
    assert settings.spotify_tokens()["refresh_token"] == "R"
    settings.clear_spotify_tokens()
    assert settings.spotify_tokens() is None
