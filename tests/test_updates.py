import httpx

from bpmmonster import updates as U


def resp(status=200, **data):
    return httpx.MockTransport(lambda req: httpx.Response(status, json=data))


def test_versions():
    assert U.parse_version("v0.10.2") == (0, 10, 2)
    assert U.is_newer("0.10.0", "0.9.9")
    assert U.is_newer("v1.0", "0.9")
    assert not U.is_newer("0.2", "0.2.0")
    assert not U.is_newer("0.1.9", "0.2.0")


def test_finds_newer_release():
    t = resp(tag_name="v0.3.0", html_url="https://x/r", body="- faster lookup")
    rel = U.check_for_update("0.2.0", transport=t)
    assert rel == U.Release("0.3.0", "https://x/r", "- faster lookup")


def test_no_update_when_same_skipped_or_offline():
    assert U.check_for_update("0.3.0", transport=resp(tag_name="v0.3.0")) is None
    assert U.check_for_update("0.2.0", skipped="0.3.0", transport=resp(tag_name="v0.3.0")) is None
    assert U.check_for_update("0.2.0", skipped="0.3.0", transport=resp(tag_name="v0.4.0")) is not None
    assert U.check_for_update("0.2.0", transport=resp(404, message="Not Found")) is None
    assert U.check_for_update("0.2.0", transport=resp(tag_name="v9", draft=True)) is None

    def boom(req):
        raise httpx.ConnectError("offline")
    assert U.check_for_update("0.2.0", transport=httpx.MockTransport(boom)) is None


def test_settings(tmp_path, monkeypatch):
    from bpmmonster import settings
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "s.json"))
    assert settings.update_check_enabled() and settings.skipped_version() is None
    settings.set_update_check_enabled(False)
    settings.set_skipped_version("0.3.0")
    assert not settings.update_check_enabled() and settings.skipped_version() == "0.3.0"


def test_analysis_workers_setting(tmp_path, monkeypatch):
    from bpmmonster import settings
    monkeypatch.setenv(settings.ENV_SETTINGS, str(tmp_path / "s.json"))
    assert settings.analysis_workers() is None
    settings.set_analysis_workers(1)
    assert settings.analysis_workers() == 1
    settings.set_analysis_workers(None)
    assert settings.analysis_workers() is None
