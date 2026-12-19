"""GetSongBPM API client: throttled, retried, transport injectable for tests."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable

import httpx

BASE_URL = "https://api.getsong.co"
MIN_INTERVAL = 1.2  # seconds between requests (API allows ~3000/hour)
MAX_RETRIES = 3
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
ATTRIBUTION = "BPM and key data from GetSongBPM: https://getsongbpm.com"


_EXTRAS = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")
_DASH_TAIL = re.compile(r"\s+[-\u2013\u2014]\s+.*$")
_FEAT_TAIL = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", re.IGNORECASE)
_ARTIST_SPLIT = re.compile(r"\s*(?:,|&|\bx\b|\bfeat\.?|\bft\.?|\bfeaturing\b|\bwith\b)\s+", re.IGNORECASE)


def search_title(title: str) -> str:
    """'Way 2 Sexy (with Future) [edit]' / 'Song - X Remix' -> the bare song name GetSongBPM indexes."""
    s = _EXTRAS.sub("", title)
    s = _DASH_TAIL.sub("", s)
    s = _FEAT_TAIL.sub("", s)
    return " ".join(s.split()) or title.strip()


def main_artist(artist: str) -> str:
    """'Drake, Future, Young Thug' -> 'Drake'."""
    return _ARTIST_SPLIT.split(artist.strip(), maxsplit=1)[0].strip() if artist else ""


class LookupFailed(Exception):
    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class Hit:
    id: str
    title: str
    artist: str
    tempo: float | None
    key: str | None


class GetSongBPM:
    def __init__(self, api_key: str, client: httpx.Client | None = None,
                 min_interval: float = MIN_INTERVAL,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=15)
        self.min_interval = min_interval
        self._sleep = sleep
        self._clock = clock
        self._last = float("-inf")

    def search(self, title: str, artist: str) -> list[Hit]:
        """Song + main artist first; if that finds nothing, the song name alone
        (the matcher then checks the artist, so wrong artists don't auto-apply)."""
        song, who = search_title(title), main_artist(artist)
        if who:
            hits = self._query({"type": "both", "lookup": f"song:{song} artist:{who}"})
            if hits:
                return hits
        return self._query({"type": "song", "lookup": song})

    def _query(self, params: dict) -> list[Hit]:
        data = self._get("/search/", params)
        items = data.get("search")
        if not isinstance(items, list):  # {"search": {"error": "no result"}}
            return []
        return [self._hit(i) for i in items
                if isinstance(i, dict) and i.get("title") is not None]

    @staticmethod
    def _hit(item: dict) -> Hit:
        try:
            tempo = float(item.get("tempo") or "")
        except ValueError:
            tempo = None
        if tempo is not None and tempo <= 0:
            tempo = None
        artist = item.get("artist") or {}
        return Hit(
            id=str(item.get("id", "")),
            title=str(item.get("title", "")),
            artist=str(artist.get("name", "")) if isinstance(artist, dict) else "",
            tempo=tempo,
            key=(item.get("key_of") or None),
        )

    def _throttle(self) -> None:
        wait = self._last + self.min_interval - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._last = self._clock()

    def _get(self, path: str, params: dict) -> dict:
        params = {"api_key": self.api_key, **params}
        error = LookupFailed("no attempt made", True)
        for attempt in range(MAX_RETRIES + 1):
            self._throttle()
            try:
                resp = self.client.get(BASE_URL + path, params=params)
            except httpx.TransportError as exc:
                error = LookupFailed(f"network error: {exc}", True)
            else:
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code not in RETRYABLE_STATUS:
                    raise LookupFailed(f"HTTP {resp.status_code}", False)
                error = LookupFailed(f"HTTP {resp.status_code}", True)
            if attempt < MAX_RETRIES:
                self._sleep(2 ** attempt)
        raise error
