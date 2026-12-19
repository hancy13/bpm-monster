# src/bpmmonster/lookup/run.py
"""Look up pending tracks online, cache the result, apply strong matches, resolve."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Callable, Protocol

from bpmmonster.harmony.camelot import parse_key
from bpmmonster.lookup.getsongbpm import Hit, LookupFailed
from bpmmonster.lookup.matching import STRONG, WEAK, match_score
from bpmmonster.model.values import Candidate, Source
from bpmmonster.pipeline import resolve_track
from bpmmonster.store import lookups as L
from bpmmonster.store import tracks as T

ONLINE_CONF = 0.8
SOURCE = Source.GETSONGBPM


class SearchClient(Protocol):
    def search(self, title: str, artist: str) -> list[Hit]: ...


@dataclass
class LookupReport:
    matched: int = 0
    suggested: int = 0
    no_match: int = 0
    errors: int = 0


def _apply(conn: sqlite3.Connection, track_id: int, bpm: float | None, key_text: str | None) -> None:
    if bpm:
        T.set_candidate(conn, track_id, Candidate("bpm", f"{bpm:.2f}", SOURCE, ONLINE_CONF))
    key = parse_key(key_text)
    if key:
        T.set_candidate(conn, track_id, Candidate("key", str(key), SOURCE, ONLINE_CONF))


def lookup_pending(conn: sqlite3.Connection, client: SearchClient, limit: int | None = None,
                   on_result: Callable[[sqlite3.Row, L.LookupRecord], None] | None = None,
                   only_ids=None, force: bool = False) -> LookupReport:
    rows = L.tracks_needing_lookup(conn, SOURCE, only_ids, force)
    if limit is not None:
        rows = rows[:limit]
    rep = LookupReport()
    for row in rows:
        try:
            hits = client.search(row["title"], row["artist"])
        except LookupFailed as exc:
            with conn:
                L.save_lookup(conn, row["id"], SOURCE, L.LookupRecord("error", error=str(exc)))
            rep.errors += 1
            if not exc.retryable:  # e.g. bad API key: stop instead of failing every track
                raise
            continue
        scored = [(match_score(row["title"], row["artist"], h.title, h.artist), h) for h in hits]
        score, best = max(scored, key=lambda p: p[0]) if scored else (0.0, None)
        if best and score >= STRONG:
            rec = L.LookupRecord("matched", round(score, 3), best.title, best.artist, best.tempo, best.key)
            rep.matched += 1
        elif best and score >= WEAK:
            rec = L.LookupRecord("suggested", round(score, 3), best.title, best.artist, best.tempo, best.key)
            rep.suggested += 1
        else:
            rec = L.LookupRecord("no_match", round(score, 3))
            rep.no_match += 1
        with conn:
            L.save_lookup(conn, row["id"], SOURCE, rec)
            if rec.status == "matched":
                _apply(conn, row["id"], rec.hit_bpm, rec.hit_key)
                resolve_track(conn, row["id"])
        if on_result:
            on_result(row, rec)
    return rep


def accept_suggestion(conn: sqlite3.Connection, track_id: int) -> None:
    rec = L.get_lookup(conn, track_id, SOURCE)
    if rec is None or rec.status != "suggested":
        raise ValueError(f"track {track_id} has no pending suggestion")
    with conn:
        _apply(conn, track_id, rec.hit_bpm, rec.hit_key)
        L.save_lookup(conn, track_id, SOURCE, L.LookupRecord(
            "matched", rec.match_score, rec.hit_title, rec.hit_artist, rec.hit_bpm, rec.hit_key))
        resolve_track(conn, track_id)
