import json
from pathlib import Path

import httpx
import pytest

from bpmmonster.lookup.getsongbpm import GetSongBPM, LookupFailed

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "getsongbpm_search.json").read_text(encoding="utf-8"))


class Clock:
    def __init__(self):
        self.t = 0.0
        self.sleeps = []

    def now(self):
        return self.t

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s


def make(handler, clock=None):
    clock = clock or Clock()
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GetSongBPM("KEY", client=client, sleep=clock.sleep, clock=clock.now), clock


def test_search_parses_hits_and_sends_query():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(200, json=FIXTURE)

    api, _ = make(handler)
    hits = api.search("Hung Up", "Madonna")
    assert seen["api_key"] == "KEY"
    assert seen["type"] == "both"
    assert seen["lookup"] == "song:Hung Up artist:Madonna"
    assert hits[0].title == FIXTURE["search"][0]["title"]
    assert hits[0].artist == FIXTURE["search"][0]["artist"]["name"]
    assert hits[0].tempo == float(FIXTURE["search"][0]["tempo"])


def test_search_without_artist_uses_song_only():
    seen = {}

    def handler(request):
        seen.update(dict(request.url.params))
        return httpx.Response(200, json=FIXTURE)

    api, _ = make(handler)
    api.search("Bruja", "")
    assert seen["type"] == "song"
    assert seen["lookup"] == "Bruja"


def test_no_result_is_empty_list():
    api, _ = make(lambda r: httpx.Response(200, json={"search": {"error": "no result"}}))
    assert api.search("Nothing", "Nobody") == []


def test_bad_tempo_becomes_none():
    body = {"search": [{"id": "x", "title": "T", "tempo": "", "key_of": "", "artist": {"name": "A"}}]}
    api, _ = make(lambda r: httpx.Response(200, json=body))
    hit = api.search("T", "A")[0]
    assert hit.tempo is None and hit.key is None


def test_retries_on_429_then_succeeds():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(429) if len(calls) == 1 else httpx.Response(200, json=FIXTURE)

    api, clock = make(handler)
    assert api.search("Hung Up", "Madonna")
    assert len(calls) == 2
    assert 1 in clock.sleeps  # backoff 2**0


def test_gives_up_after_retries():
    api, _ = make(lambda r: httpx.Response(503))
    with pytest.raises(LookupFailed) as exc:
        api.search("Hung Up", "Madonna")
    assert exc.value.retryable


def test_bad_key_is_not_retryable():
    api, _ = make(lambda r: httpx.Response(401))
    with pytest.raises(LookupFailed) as exc:
        api.search("Hung Up", "Madonna")
    assert not exc.value.retryable


def test_throttles_between_requests():
    api, clock = make(lambda r: httpx.Response(200, json=FIXTURE))
    api.search("a", "b")
    api.search("c", "d")
    assert clock.sleeps and clock.sleeps[-1] == pytest.approx(api.min_interval)


def test_search_cleans_spotify_titles_and_uses_main_artist():
    from bpmmonster.lookup.getsongbpm import main_artist, search_title
    assert search_title("Way 2 Sexy (with Future & Young Thug)") == "Way 2 Sexy"
    assert search_title("g-town euphoria (luna) [edit]") == "g-town euphoria"
    assert search_title("Make You Scream - Isabella Lovestory & Kamixlo Remix") == "Make You Scream"
    assert search_title("Song feat. Someone") == "Song"
    assert search_title("(Untitled)") == "(Untitled)"
    assert main_artist("Drake, Future, Young Thug") == "Drake"
    assert main_artist("Jowell & Randy") == "Jowell"
    assert main_artist("Tainy") == "Tainy"


def test_search_falls_back_to_song_only_when_both_finds_nothing():
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        if request.url.params["type"] == "both":
            return httpx.Response(200, json={"search": {"error": "no result"}})
        return httpx.Response(200, json=FIXTURE)

    api, _ = make(handler)
    hits = api.search("Hung Up (Radio Edit)", "Madonna, Someone")
    assert [p["lookup"] for p in seen] == ["song:Hung Up artist:Madonna", "Hung Up"]
    assert hits
