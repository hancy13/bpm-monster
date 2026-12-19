# tests/test_lookup_run.py
from dataclasses import dataclass

import pytest

from bpmmonster.lookup.getsongbpm import Hit, LookupFailed
from bpmmonster.lookup.run import accept_suggestion, lookup_pending
from bpmmonster.model.values import Candidate, Source
from bpmmonster.store import lookups as L
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect


@dataclass
class Info:
    path: str
    file_hash: str
    title: str
    artist: str
    duration: float | None = None
    genre: str | None = None


class FakeClient:
    def __init__(self, results):
        self.results = results  # title -> list[Hit] | Exception
        self.calls = []

    def search(self, title, artist):
        self.calls.append((title, artist))
        r = self.results.get(title, [])
        if isinstance(r, Exception):
            raise r
        return r


def lib(tmp_path, *titles):
    conn = connect(tmp_path / "lib.sqlite")
    ids = {}
    for i, (artist, title) in enumerate(titles):
        ids[title] = T.upsert_file_track(conn, Info(str(tmp_path / f"{i}.wav"), f"h{i}", title, artist))[0]
    conn.commit()
    return conn, ids


def test_strong_match_adds_candidates_and_resolves(tmp_path):
    conn, ids = lib(tmp_path, ("ROSALÍA", "Porcelana"))
    T.set_candidate(conn, ids["Porcelana"], Candidate("bpm", "88.64", Source.ANALYSIS, 0.7))
    client = FakeClient({"Porcelana": [Hit("1", "Porcelana", "Rosalía", 132.0, "Am")]})
    rep = lookup_pending(conn, client)
    assert (rep.matched, rep.suggested, rep.no_match, rep.errors) == (1, 0, 0, 0)
    res = T.get_resolved(conn, ids["Porcelana"])
    assert res["bpm"].value == "132.00"
    assert res["key"].value == "8A"
    assert L.get_lookup(conn, ids["Porcelana"], Source.GETSONGBPM).status == "matched"


def test_weak_match_is_only_a_suggestion_until_accepted(tmp_path):
    conn, ids = lib(tmp_path, ("Madonna", "Hung Up"))
    client = FakeClient({"Hung Up": [Hit("2", "Hung Up (Tracy Young Remix)", "Madonna", 128.0, None)]})
    rep = lookup_pending(conn, client)
    assert rep.suggested == 1
    assert T.get_candidates(conn, ids["Hung Up"], "bpm") == []
    accept_suggestion(conn, ids["Hung Up"])
    assert T.get_resolved(conn, ids["Hung Up"])["bpm"].value == "128.00"
    assert L.get_lookup(conn, ids["Hung Up"], Source.GETSONGBPM).status == "matched"


def test_accept_without_suggestion_raises(tmp_path):
    conn, ids = lib(tmp_path, ("Madonna", "Hung Up"))
    with pytest.raises(ValueError):
        accept_suggestion(conn, ids["Hung Up"])


def test_no_match_and_cached(tmp_path):
    conn, ids = lib(tmp_path, ("Madonna", "Hung Up"))
    client = FakeClient({"Hung Up": [Hit("3", "Frozen", "Madonna", 107.0, None)]})
    assert lookup_pending(conn, client).no_match == 1
    assert lookup_pending(conn, client).no_match == 0  # cached, not asked again
    assert len(client.calls) == 1


def test_retryable_error_is_recorded_and_run_continues(tmp_path):
    conn, ids = lib(tmp_path, ("A", "One"), ("B", "Two"))
    client = FakeClient({"One": LookupFailed("HTTP 503", True), "Two": [Hit("4", "Two", "B", 120.0, None)]})
    rep = lookup_pending(conn, client)
    assert (rep.errors, rep.matched) == (1, 1)
    assert L.get_lookup(conn, ids["One"], Source.GETSONGBPM).status == "error"


def test_bad_key_stops_the_run(tmp_path):
    conn, _ = lib(tmp_path, ("A", "One"), ("B", "Two"))
    client = FakeClient({"One": LookupFailed("HTTP 401", False)})
    with pytest.raises(LookupFailed):
        lookup_pending(conn, client)
    assert len(client.calls) == 1


def test_limit(tmp_path):
    conn, _ = lib(tmp_path, ("A", "One"), ("B", "Two"))
    client = FakeClient({})
    lookup_pending(conn, client, limit=1)
    assert len(client.calls) == 1
