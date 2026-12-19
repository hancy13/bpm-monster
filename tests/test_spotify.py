import base64
import hashlib
import threading
import urllib.request

import httpx
import pytest

from bpmmonster.importers import spotify as S


def test_pkce_pair_and_auth_url():
    verifier, challenge = S.pkce_pair()
    assert 43 <= len(verifier) <= 128
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == digest
    url = S.auth_url("cid", challenge, "st8")
    assert url.startswith("https://accounts.spotify.com/authorize?")
    assert "code_challenge_method=S256" in url and "state=st8" in url
    assert "redirect_uri=http%3A%2F%2F127.0.0.1%3A8765%2Fcallback" in url


def test_wait_for_code_receives_callback():
    result = {}
    th = threading.Thread(target=lambda: result.update(code=S.wait_for_code("st8", port=8799, timeout=5)))
    th.start()
    import time
    time.sleep(0.3)
    urllib.request.urlopen("http://127.0.0.1:8799/callback?code=abc&state=st8").read()
    th.join(5)
    assert result["code"] == "abc"


def test_wait_for_code_rejects_wrong_state():
    th_result = {}

    def run():
        try:
            S.wait_for_code("good", port=8798, timeout=3)
        except S.SpotifyError as exc:
            th_result["err"] = str(exc)
    th = threading.Thread(target=run)
    th.start()
    import time
    time.sleep(0.3)
    try:
        urllib.request.urlopen("http://127.0.0.1:8798/callback?code=abc&state=evil").read()
    except Exception:
        pass
    th.join(5)
    assert "state" in th_result["err"]


def make_client(handler, tokens=None):
    saved = {}
    c = S.SpotifyClient("cid", tokens or {"access_token": "A", "refresh_token": "R", "expires_at": 9e12},
                        on_tokens=saved.update, transport=httpx.MockTransport(handler))
    return c, saved


def test_lists_playlists_with_paging():
    def handler(req):
        if req.url.path == "/v1/me/playlists" and "offset=50" not in str(req.url):
            return httpx.Response(200, json={"items": [{"id": "p1", "name": "One", "snapshot_id": "s",
                                                        "items": {"total": 3}, "owner": {"display_name": "me"}}],
                                             "next": "https://api.spotify.com/v1/me/playlists?offset=50&limit=50"})
        # older responses carry the (now deprecated) "tracks" object instead of "items"
        return httpx.Response(200, json={"items": [{"id": "p2", "name": "Two", "snapshot_id": "t",
                                                    "tracks": {"total": 1}, "owner": {"display_name": None}}],
                                         "next": None})
    c, _ = make_client(handler)
    pls = c.playlists()
    assert [(p.name, p.total, p.owner) for p in pls] == [("One", 3, "me"), ("Two", 1, "")]


def test_playlist_tracks_skip_local_and_episodes():
    paths = []

    def handler(req):
        paths.append(req.url.path)
        return httpx.Response(200, json={"items": [
            {"item": {"id": "t1", "name": "Bruja", "type": "track", "duration_ms": 201000, "is_local": False,
                      "artists": [{"name": "A"}, {"name": "B"}]}},
            {"track": {"id": "t2", "name": "Legacy", "type": "track", "duration_ms": 1000, "artists": []}},
            {"item": {"id": None, "name": "My mp3", "type": "track", "is_local": True, "artists": []}},
            {"item": {"id": "e1", "name": "Podcast", "type": "episode", "artists": []}},
            {"item": None},
        ], "next": None})
    c, _ = make_client(handler)
    tracks = c.playlist_tracks("p1")
    assert paths == ["/v1/playlists/p1/items"]
    assert tracks == [S.SpotifyTrack("t1", "Bruja", "A, B", 201.0), S.SpotifyTrack("t2", "Legacy", "", 1.0)]


def test_refreshes_expired_token():
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.host == "accounts.spotify.com":
            assert b"grant_type=refresh_token" in req.content
            return httpx.Response(200, json={"access_token": "NEW", "expires_in": 3600})
        assert req.headers["Authorization"] == "Bearer NEW"
        return httpx.Response(200, json={"items": [], "next": None})
    c, saved = make_client(handler, {"access_token": "OLD", "refresh_token": "R", "expires_at": 0})
    c.playlists()
    assert calls[0] == "/api/token" and saved["access_token"] == "NEW" and saved["refresh_token"] == "R"


def test_auth_failure_raises():
    c, _ = make_client(lambda req: httpx.Response(401, json={"error": {"message": "bad"}}))
    with pytest.raises(S.SpotifyError):
        c.playlists()
