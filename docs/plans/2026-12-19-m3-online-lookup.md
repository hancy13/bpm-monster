# BPM Monster — Milestone 3: Online Lookup — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Commits:** the user commits and pushes themselves. At each "Checkpoint" step, stop and report with a suggested commit message. Never run `git commit` and never add a Co-Authored-By trailer.
>
> **Order:** this milestone runs **before** Milestone 2 (UI). The real-music test of M1 showed local analysis alone isn't reliable enough (1 of 4 BPMs right), so a second source comes first.

**Goal:** Fetch BPM and key for every track from GetSongBPM, use them as `getsongbpm` candidates (confidence 0.8), keep weak title matches as suggestions you accept, and fix the two error types found on real music: small tempo imprecision (136.8 vs 139) and 2:3 triplet errors (88.6 vs 132).

**Architecture:** A new `lookup` package: `matching.py` (pure title/artist similarity), `getsongbpm.py` (HTTP client with throttling, retries and an injectable transport), `run.py` (looks up pending tracks, stores the results and resolves). A new `lookups` table caches every result, so no track is ever queried twice unless it errored. The BPM resolver gains a confidence tie-break and supported-only 2:3 / 3:2 versions. The API key lives in a settings file in the per-user data folder, never in the repo.

**Tech Stack:** existing M1 stack + `httpx` (with `httpx.MockTransport` in tests).

**Spec refs:** [docs/spec.md](../spec.md) §6 (resolution), §9 (GetSongBPM), §11 (offline / weak matches).

---

## File structure

```
src/bpmmonster/settings.py              API key storage (settings.json in the data folder, env override)
src/bpmmonster/lookup/__init__.py
src/bpmmonster/lookup/matching.py       normalize_title, normalize_artist, match_score, STRONG/WEAK
src/bpmmonster/lookup/getsongbpm.py     GetSongBPM client, Hit, LookupFailed, ATTRIBUTION
src/bpmmonster/lookup/run.py            lookup_pending, accept_suggestion
src/bpmmonster/store/lookups.py         LookupRecord, save/get, tracks_needing_lookup, list_suggestions
src/bpmmonster/store/db.py              (modify) add lookups table, user_version 2
src/bpmmonster/model/values.py          (modify) Flag.TRIPLET
src/bpmmonster/resolve/bpm.py           (replace) tie-break + supported 2:3 / 3:2
src/bpmmonster/cli.py                   (modify) set-key, lookup, suggestions, accept
pyproject.toml                          (modify) add httpx
tests/fixtures/getsongbpm_search.json   recorded search response (API key scrubbed)
tests/test_settings.py, test_matching.py, test_getsongbpm.py, test_lookups_store.py,
tests/test_lookup_run.py, test_resolve_bpm.py (extend), test_cli_lookup.py
```

---

### Task 1: API key and real response shape (with the user)

**Files:**
- Create: `tests/fixtures/getsongbpm_search.json`

- [ ] **Step 1:** The user registers for a free API key at https://getsongbpm.com/api. The site requires a backlink to getsongbpm.com in apps that use the data; BPM Monster prints `ATTRIBUTION` after lookups, and the UI's About box will show it in M2. The user pastes the key into chat or saves it in Task 2 with `set-key`. **Never write the key into any file inside the repo.**
- [ ] **Step 2:** Confirm the base URL and response shape with one real request. Don't print the key in your output:

```powershell
$k = Read-Host "GetSongBPM key"; curl.exe -s "https://api.getsong.co/search/?api_key=$k&type=both&lookup=song:Hung%20Up%20artist:Madonna"
```

Expected: JSON like `{"search": [{"id": "...", "title": "Hung Up", "tempo": "125", "key_of": "...", "artist": {"name": "Madonna", ...}, ...}]}`. If the host or field names differ (e.g. the API moved back to `api.getsongbpm.com`), update `BASE_URL` and `_hit()` in Task 4 to match, and note the change in the report.

- [ ] **Step 3:** Save that response (trimmed to the first 2 hits, no key anywhere in it) as `tests/fixtures/getsongbpm_search.json`. If the real request can't be made yet, use this stand-in, which matches the documented shape, and replace it once the key exists:

```json
{"search": [
  {"id": "aaa111", "title": "Hung Up", "tempo": "125", "time_sig": "4/4", "key_of": "Dm", "open_key": "",
   "artist": {"id": "m1", "name": "Madonna"}, "album": {"title": "Confessions on a Dance Floor", "year": "2005"}},
  {"id": "bbb222", "title": "Hung Up (Tracy Young Remix)", "tempo": "128", "time_sig": "4/4", "key_of": "C♯m", "open_key": "",
   "artist": {"id": "m1", "name": "Madonna"}, "album": {"title": "Hung Up", "year": "2005"}}
]}
```

- [ ] **Step 4: Checkpoint**: report the confirmed URL and field names.

---

### Task 2: Settings (API key storage)

**Files:**
- Create: `src/bpmmonster/settings.py`
- Test: `tests/test_settings.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_settings.py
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python.exe -m pytest tests/test_settings.py -v`
Expected: FAIL with `ImportError: cannot import name 'settings'`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/settings.py
"""User settings (API keys etc.) stored in the per-user data folder, never in the repo."""
from __future__ import annotations

import json
import os
from pathlib import Path

import platformdirs

ENV_KEY = "BPMMONSTER_GETSONGBPM_KEY"
ENV_SETTINGS = "BPMMONSTER_SETTINGS"  # override the settings file path (tests)


def data_dir() -> Path:
    return Path(platformdirs.user_data_dir("bpmmonster", appauthor=False))


def settings_path() -> Path:
    override = os.environ.get(ENV_SETTINGS)
    return Path(override) if override else data_dir() / "settings.json"


def load() -> dict:
    p = settings_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save(data: dict) -> None:
    p = settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")


def getsongbpm_key() -> str | None:
    return os.environ.get(ENV_KEY) or load().get("getsongbpm_api_key") or None


def set_getsongbpm_key(key: str) -> None:
    data = load()
    data["getsongbpm_api_key"] = key.strip()
    save(data)
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_settings.py -v`
Expected: 3 PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat: settings file for API keys`

---

### Task 3: Title/artist matching

**Files:**
- Create: `src/bpmmonster/lookup/__init__.py` (empty), `src/bpmmonster/lookup/matching.py`
- Test: `tests/test_matching.py`

Score = 0.6 × title similarity + 0.4 × primary-artist similarity, after normalising: accents stripped, leading track numbers removed, "(Original)/(Extended…)/(feat…)" and "[…]" removed, "feat. X" tails removed. ≥ 0.85 = strong (applied automatically); 0.6–0.85 = weak (suggestion only).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_matching.py
import pytest

from bpmmonster.lookup.matching import STRONG, WEAK, match_score, normalize_artist, normalize_title


@pytest.mark.parametrize("raw,expected", [
    ("I Want Your Soul (Original)", "i want your soul"),
    ("01 - Erotica", "erotica"),
    ("03. Sauna (Extended Version)", "sauna"),
    ("Memória", "memoria"),
    ("Magic Wand feat. Barry Can't Swim", "magic wand"),
    ("Finally [12″ Choice Mix]", "finally"),
    ("Is This Love?", "is this love"),
])
def test_normalize_title(raw, expected):
    assert normalize_title(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("ROSALÍA & Carminho", "rosalia"),
    ("The Avalanches feat. Cola Boyy & Mick Jones", "the avalanches"),
    ("Panda Bear, Sonic Boom", "panda bear"),
    ("", ""),
])
def test_normalize_artist(raw, expected):
    assert normalize_artist(raw) == expected


def test_strong_matches():
    assert match_score("Hung Up", "Madonna", "Hung Up", "Madonna") == pytest.approx(1.0)
    assert match_score("Porcelana", "ROSALÍA", "Porcelana", "Rosalía") >= STRONG
    assert match_score("01 - Erotica", "Madonna", "Erotica", "Madonna") >= STRONG
    assert match_score("Magic Wand", "The Avalanches feat. Barry Can’t Swim", "Magic Wand", "The Avalanches") >= STRONG


def test_remix_is_only_a_suggestion():
    s = match_score("Hung Up", "Madonna", "Hung Up (Tracy Young Remix)", "Madonna")
    assert WEAK <= s < STRONG


def test_different_song_is_rejected():
    assert match_score("Hung Up", "Madonna", "Frozen", "Madonna") < WEAK


def test_missing_artist_never_auto_applies():
    assert match_score("Bruja", "", "Bruja", "Someone") < STRONG
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python.exe -m pytest tests/test_matching.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/lookup/matching.py
"""Decide whether an online search hit is the same recording as a library track."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

STRONG = 0.85  # applied automatically
WEAK = 0.60    # kept as a suggestion the user accepts
NO_ARTIST_CAP = 0.80  # without an artist we can't be sure enough to auto-apply

_TRACK_NO = re.compile(r"^\d{1,3}\s*[-.]?\s+")
_BRACKETS = re.compile(r"\[[^\]]*\]")
_NOISE_PARENS = re.compile(
    r"\((?:feat|ft|with|original|extended|radio|album|explicit|remaster|\d{4} version|version)[^)]*\)",
    re.IGNORECASE,
)
_FEAT_TAIL = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", re.IGNORECASE)
_ARTIST_SPLIT = re.compile(r"\s*(?:&|,|\bx\b|\band\b|\bfeat\.?|\bft\.?|\bfeaturing\b|\bwith\b)\s*", re.IGNORECASE)


def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def _words(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s.lower()).split())


def normalize_title(title: str) -> str:
    s = _TRACK_NO.sub("", title.strip())
    s = _BRACKETS.sub(" ", s)
    s = _NOISE_PARENS.sub(" ", s)
    s = _FEAT_TAIL.sub("", s)
    return _words(_ascii(s))


def normalize_artist(artist: str) -> str:
    if not artist:
        return ""
    primary = _ARTIST_SPLIT.split(artist.strip(), maxsplit=1)[0]
    return _words(_ascii(primary))


def _similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def match_score(title: str, artist: str, hit_title: str, hit_artist: str) -> float:
    t = _similarity(normalize_title(title), normalize_title(hit_title))
    if not normalize_artist(artist):
        return min(t, NO_ARTIST_CAP)
    a = _similarity(normalize_artist(artist), normalize_artist(hit_artist))
    return 0.6 * t + 0.4 * a
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_matching.py -v`
Expected: all PASS. If `test_remix_is_only_a_suggestion` lands just outside [0.6, 0.85), print the score and adjust only the thresholds' *documentation* if the value is sensible; don't change the test's intent (a remix must never auto-apply).

- [ ] **Step 5: Checkpoint**: suggested message: `feat(lookup): title and artist matching`

---

### Task 4: GetSongBPM client

**Files:**
- Modify: `pyproject.toml` (add `"httpx>=0.27",` to `dependencies`), then run `.venv/Scripts/python.exe -m pip install -e ".[dev]"`
- Create: `src/bpmmonster/lookup/getsongbpm.py`
- Test: `tests/test_getsongbpm.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_getsongbpm.py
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python.exe -m pytest tests/test_getsongbpm.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/lookup/getsongbpm.py
"""GetSongBPM API client: throttled, retried, transport injectable for tests."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

import httpx

BASE_URL = "https://api.getsong.co"
MIN_INTERVAL = 1.2  # seconds between requests (API allows ~3000/hour)
MAX_RETRIES = 3
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
ATTRIBUTION = "BPM and key data from GetSongBPM: https://getsongbpm.com"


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
        if artist:
            params = {"type": "both", "lookup": f"song:{title} artist:{artist}"}
        else:
            params = {"type": "song", "lookup": title}
        data = self._get("/search/", params)
        items = data.get("search")
        if not isinstance(items, list):  # {"search": {"error": "no result"}}
            return []
        return [self._hit(i) for i in items if isinstance(i, dict)]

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
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_getsongbpm.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat(lookup): GetSongBPM client`

---

### Task 5: Lookups table and queries

**Files:**
- Modify: `src/bpmmonster/store/db.py`: add the table below to `SCHEMA` (before the `PRAGMA` line) and change `PRAGMA user_version = 1;` to `PRAGMA user_version = 2;`
- Create: `src/bpmmonster/store/lookups.py`
- Test: `tests/test_lookups_store.py`

Schema addition:

```sql
CREATE TABLE IF NOT EXISTS lookups (
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  source TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('matched', 'suggested', 'no_match', 'error')),
  match_score REAL,
  hit_title TEXT,
  hit_artist TEXT,
  hit_bpm REAL,
  hit_key TEXT,
  error TEXT,
  fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (track_id, source)
);
```

(`CREATE TABLE IF NOT EXISTS` makes existing M1 databases pick up the table on their next `connect()`.)

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_lookups_store.py
from dataclasses import dataclass

from bpmmonster.store import lookups as L
from bpmmonster.store import tracks as T
from bpmmonster.store.db import connect

SRC = "getsongbpm"


@dataclass
class Info:
    path: str
    file_hash: str
    title: str = "Hung Up"
    artist: str = "Madonna"
    duration: float | None = None
    genre: str | None = None


def setup(tmp_path, n=1):
    conn = connect(tmp_path / "lib.sqlite")
    ids = [T.upsert_file_track(conn, Info(str(tmp_path / f"{i}.wav"), f"h{i}"))[0] for i in range(n)]
    return conn, ids


def test_save_get_and_replace(tmp_path):
    conn, (tid,) = setup(tmp_path)
    L.save_lookup(conn, tid, SRC, L.LookupRecord("suggested", 0.7, "Hung Up (Remix)", "Madonna", 128.0, "Am"))
    L.save_lookup(conn, tid, SRC, L.LookupRecord("matched", 0.95, "Hung Up", "Madonna", 125.0, "Dm"))
    rec = L.get_lookup(conn, tid, SRC)
    assert rec == L.LookupRecord("matched", 0.95, "Hung Up", "Madonna", 125.0, "Dm")


def test_needing_lookup_skips_done_and_retries_old_errors(tmp_path):
    conn, (a, b, c, d) = setup(tmp_path, 4)
    L.save_lookup(conn, a, SRC, L.LookupRecord("matched", 1.0))
    L.save_lookup(conn, b, SRC, L.LookupRecord("error", error="HTTP 503"))
    L.save_lookup(conn, c, SRC, L.LookupRecord("no_match", 0.2))
    assert [r["id"] for r in L.tracks_needing_lookup(conn, SRC)] == [d]
    conn.execute("UPDATE lookups SET fetched_at = datetime('now', '-2 days') WHERE track_id = ?", (b,))
    conn.execute("UPDATE lookups SET fetched_at = datetime('now', '-31 days') WHERE track_id = ?", (c,))
    assert [r["id"] for r in L.tracks_needing_lookup(conn, SRC)] == [b, c, d]


def test_list_suggestions(tmp_path):
    conn, (a, b) = setup(tmp_path, 2)
    L.save_lookup(conn, a, SRC, L.LookupRecord("suggested", 0.7, "Hung Up (Remix)", "Madonna", 128.0, None))
    L.save_lookup(conn, b, SRC, L.LookupRecord("matched", 0.95))
    rows = L.list_suggestions(conn, SRC)
    assert [r["track_id"] for r in rows] == [a]
    assert rows[0]["hit_title"] == "Hung Up (Remix)"
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python.exe -m pytest tests/test_lookups_store.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/store/lookups.py
"""Cached online lookup results, one row per (track, source)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass

RETRY_ERRORS_AFTER_DAYS = 1
RETRY_NO_MATCH_AFTER_DAYS = 30


@dataclass(frozen=True)
class LookupRecord:
    status: str  # matched | suggested | no_match | error
    match_score: float | None = None
    hit_title: str | None = None
    hit_artist: str | None = None
    hit_bpm: float | None = None
    hit_key: str | None = None
    error: str | None = None


_COLS = ("status", "match_score", "hit_title", "hit_artist", "hit_bpm", "hit_key", "error")


def save_lookup(conn: sqlite3.Connection, track_id: int, source: str, rec: LookupRecord) -> None:
    values = [getattr(rec, c) for c in _COLS]
    conn.execute(
        f"INSERT INTO lookups (track_id, source, {', '.join(_COLS)}) VALUES (?, ?, {', '.join('?' * len(_COLS))}) "
        f"ON CONFLICT(track_id, source) DO UPDATE SET "
        + ", ".join(f"{c} = excluded.{c}" for c in _COLS)
        + ", fetched_at = datetime('now')",
        (track_id, source, *values),
    )


def get_lookup(conn: sqlite3.Connection, track_id: int, source: str) -> LookupRecord | None:
    row = conn.execute(
        f"SELECT {', '.join(_COLS)} FROM lookups WHERE track_id = ? AND source = ?", (track_id, source)
    ).fetchone()
    return LookupRecord(*[row[c] for c in _COLS]) if row else None


def tracks_needing_lookup(conn: sqlite3.Connection, source: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT t.id, t.title, t.artist FROM tracks t "
        "LEFT JOIN lookups l ON l.track_id = t.id AND l.source = ? "
        "WHERE t.title != '' AND (l.track_id IS NULL "
        "  OR (l.status = 'error' AND l.fetched_at < datetime('now', ?)) "
        "  OR (l.status = 'no_match' AND l.fetched_at < datetime('now', ?))) "
        "ORDER BY t.id",
        (source, f"-{RETRY_ERRORS_AFTER_DAYS} days", f"-{RETRY_NO_MATCH_AFTER_DAYS} days"),
    ).fetchall()


def list_suggestions(conn: sqlite3.Connection, source: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT l.track_id, t.artist, t.title, l.hit_title, l.hit_artist, l.hit_bpm, l.hit_key, l.match_score "
        "FROM lookups l JOIN tracks t ON t.id = l.track_id "
        "WHERE l.source = ? AND l.status = 'suggested' ORDER BY t.artist, t.title",
        (source,),
    ).fetchall()
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_lookups_store.py tests/test_store.py -v`
Expected: all PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat(store): cached lookup results`

---

### Task 6: Resolver: confidence tie-break and supported 2:3 / 3:2

**Files:**
- Modify: `src/bpmmonster/model/values.py`: add `TRIPLET = "triplet_relation"` to `class Flag`
- Replace: `src/bpmmonster/resolve/bpm.py`
- Test: `tests/test_resolve_bpm.py` (append)

Rules added (spec §6, updated):
- When sources agree within 2%, the **more confident** source's exact value wins (tie-break +0.01 × confidence). Real case: Waschesalon, analysis 136.76 / online 139 → 139.
- ×⅔ and ×1.5 versions are considered **only** when another source supports that value (−0.1 penalty). A source related to the winner only by 3:2 raises `triplet_relation`, not `disagreement`. Real case: Porcelana, analysis 88.64 / online 132 → 132.
- Never applied from one source alone.

- [ ] **Step 1: Append the failing tests**

```python
# append to tests/test_resolve_bpm.py

# Found on real music: small analysis drift and 2:3 triplet errors.
def test_agreeing_sources_take_the_more_confident_value():
    r = resolve_bpm([c(136.76, Source.ANALYSIS, 0.7), c(139, Source.GETSONGBPM, 0.8)], None)  # Waschesalon
    assert r.value == "139.00"
    assert Flag.DISAGREEMENT not in r.flags
    assert r.confidence == 1.0


def test_triplet_error_fixed_when_online_supports_it():
    r = resolve_bpm([c(88.64, Source.ANALYSIS, 0.7), c(132, Source.GETSONGBPM, 0.8)], None)  # Porcelana
    assert r.value == "132.00"
    assert Flag.TRIPLET in r.flags
    assert Flag.DISAGREEMENT not in r.flags


def test_triplet_never_applied_from_one_source():
    r = resolve_bpm([c(88.64, Source.ANALYSIS, 0.7)], None)
    assert r.value == "88.64"
    assert Flag.TRIPLET not in r.flags
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python.exe -m pytest tests/test_resolve_bpm.py -v`
Expected: the 3 new tests FAIL (`AttributeError: TRIPLET` first, then wrong values)

- [ ] **Step 3: Add the flag**, then replace `src/bpmmonster/resolve/bpm.py` with:

```python
# src/bpmmonster/resolve/bpm.py
"""Pick a track's final BPM from all candidates, fixing half/double and supported 2:3 errors."""
from __future__ import annotations

from bpmmonster.model.values import Candidate, Flag, Resolved, Source

AGREE_TOL = 0.02
LIKELY_ZONE = (75.0, 150.0)
MULTIPLIERS = (0.5, 1.0, 2.0)
TRIPLET_MULTIPLIERS = (2 / 3, 1.5)  # only when another source supports the result
GENRE_BONUS = 1.0
ZONE_BONUS = 0.3
MULTIPLIED_PENALTY = 0.05
TRIPLET_PENALTY = 0.1
TIE_BREAK = 0.01  # agreeing sources: prefer the more confident one's exact value
LOW_CONFIDENCE = 0.5


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= AGREE_TOL * max(a, b)


def resolve_bpm(cands: list[Candidate], genre_range: tuple[float, float] | None) -> Resolved:
    bpm = [c for c in cands if c.field == "bpm"]
    manual = [c for c in bpm if c.source == Source.MANUAL]
    if manual:
        return Resolved(f"{float(manual[-1].value):.2f}", 1.0, ())
    if not bpm:
        return Resolved(None, 0.0, (Flag.LOW_CONFIDENCE,))

    vals = [(float(c.value), c) for c in bpm]
    total = sum(c.confidence for _, c in vals)

    def support(v: float, exclude: Candidate | None = None) -> float:
        return sum(c.confidence for raw, c in vals if c is not exclude and _close(raw, v))

    best_v, best_score = vals[0][0], float("-inf")
    for raw, cand in vals:
        options = [(m, 0.0 if m == 1.0 else MULTIPLIED_PENALTY) for m in MULTIPLIERS]
        options += [(m, TRIPLET_PENALTY) for m in TRIPLET_MULTIPLIERS if support(raw * m, exclude=cand) > 0]
        for m, penalty in options:
            v = raw * m
            score = support(v) - penalty + TIE_BREAK * cand.confidence
            if genre_range and genre_range[0] <= v <= genre_range[1]:
                score += GENRE_BONUS
            # Always applied, so a genre match alone can't drag a confident,
            # normal-tempo reading out of range (found on real music: Hum, Janet Jackson).
            if LIKELY_ZONE[0] <= v <= LIKELY_ZONE[1]:
                score += ZONE_BONUS
            if score > best_score:
                best_v, best_score = v, score

    def fits(raw: float) -> bool:
        return any(_close(raw * m, best_v) for m in MULTIPLIERS)

    def fits_triplet(raw: float) -> bool:
        return any(_close(raw * m, best_v) for m in TRIPLET_MULTIPLIERS)

    s = sum(c.confidence for raw, c in vals if fits(raw) or fits_triplet(raw))
    confidence = round(min(1.0, s) * (s / total), 3) if total > 0 else 0.0

    flags: list[str] = []
    analysis = [raw for raw, c in vals if c.source == Source.ANALYSIS]
    if analysis and not any(_close(a, best_v) for a in analysis) and any(fits(a) for a in analysis):
        flags.append(Flag.HALF_DOUBLE)
    if any(not fits(raw) and fits_triplet(raw) for raw, _ in vals):
        flags.append(Flag.TRIPLET)
    if any(not fits(raw) and not fits_triplet(raw) for raw, _ in vals):
        flags.append(Flag.DISAGREEMENT)
    if genre_range and not (genre_range[0] <= best_v <= genre_range[1]):
        flags.append(Flag.OUTSIDE_GENRE)
    if confidence < LOW_CONFIDENCE:
        flags.append(Flag.LOW_CONFIDENCE)
    return Resolved(f"{best_v:.2f}", confidence, tuple(flags))
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_resolve_bpm.py -v`
Expected: all PASS, including the 11 existing tests (they must not change)

- [ ] **Step 5: Checkpoint**: suggested message: `feat(resolve): prefer confident sources, supported 2:3 fixes`

---

### Task 7: Lookup run (store results, apply, accept suggestions)

**Files:**
- Create: `src/bpmmonster/lookup/run.py`
- Test: `tests/test_lookup_run.py`

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python.exe -m pytest tests/test_lookup_run.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement**

```python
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
                   on_result: Callable[[sqlite3.Row, L.LookupRecord], None] | None = None) -> LookupReport:
    rows = L.tracks_needing_lookup(conn, SOURCE)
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
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_lookup_run.py -v`, then `.venv/Scripts/python.exe -m pytest -q`
Expected: all PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat(lookup): online lookup run with suggestions`

---

### Task 8: CLI commands

**Files:**
- Modify: `src/bpmmonster/cli.py`
- Test: `tests/test_cli_lookup.py`

New commands: `set-key KEY`, `lookup [--limit N]`, `suggestions`, `accept TRACK_ID`.

- [ ] **Step 1: Write the failing tests**

```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python.exe -m pytest tests/test_cli_lookup.py -v`
Expected: FAIL (`invalid choice: 'lookup'`, SystemExit 2 from argparse)

- [ ] **Step 3: Implement**: add to `src/bpmmonster/cli.py`.

Imports (top of file):

```python
from bpmmonster import settings
from bpmmonster.lookup.getsongbpm import ATTRIBUTION, GetSongBPM, LookupFailed
from bpmmonster.lookup.run import accept_suggestion, lookup_pending
from bpmmonster.model.values import Source
from bpmmonster.store import lookups as L
```

Command functions (above `COMMANDS`):

```python
def cmd_set_key(conn, args) -> int:
    settings.set_getsongbpm_key(args.key)
    print(f"GetSongBPM key saved to {settings.settings_path()}")
    return 0


def cmd_lookup(conn, args) -> int:
    key = settings.getsongbpm_key()
    if not key:
        print("No GetSongBPM API key. Get a free one at https://getsongbpm.com/api, "
              "then run: bpmmonster set-key YOUR_KEY", file=sys.stderr)
        return 2

    def progress(row, rec):
        extra = f" → {rec.hit_artist} - {rec.hit_title}: {rec.hit_bpm} BPM, {rec.hit_key}" if rec.hit_title else ""
        print(f"  {rec.status:<9} {row['artist']} - {row['title']}{extra}")

    try:
        rep = lookup_pending(conn, GetSongBPM(key), limit=args.limit, on_result=progress)
    except LookupFailed as exc:
        print(f"Lookup stopped: {exc}. Check your API key with set-key.", file=sys.stderr)
        return 2
    print(f"{rep.matched} matched, {rep.suggested} suggestions, {rep.no_match} not found, {rep.errors} errors")
    print(ATTRIBUTION)
    return 0


def cmd_suggestions(conn, args) -> int:
    rows = L.list_suggestions(conn, Source.GETSONGBPM)
    if not rows:
        print("no suggestions")
        return 0
    for r in rows:
        print(f"{r['track_id']:>4}  {r['artist']} - {r['title']}  →  {r['hit_artist']} - {r['hit_title']}  "
              f"({r['hit_bpm']} BPM, {r['hit_key']}, match {r['match_score']:.2f})")
    print("Accept one with: bpmmonster accept TRACK_ID")
    return 0


def cmd_accept(conn, args) -> int:
    try:
        accept_suggestion(conn, args.track_id)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(f"track {args.track_id}: online values accepted")
    return 0
```

Register them. Extend `COMMANDS`:

```python
COMMANDS = {"scan": cmd_scan, "list": cmd_list, "set": cmd_set, "golden": cmd_golden,
            "set-key": cmd_set_key, "lookup": cmd_lookup, "suggestions": cmd_suggestions, "accept": cmd_accept}
```

and add the parsers in `main()` before `args = p.parse_args(argv)`:

```python
    sk = sub.add_parser("set-key", help="save your GetSongBPM API key")
    sk.add_argument("key")
    lk = sub.add_parser("lookup", help="fetch BPM/key online for tracks not looked up yet")
    lk.add_argument("--limit", type=int, default=None)
    sub.add_parser("suggestions", help="weak online matches waiting for you")
    ac = sub.add_parser("accept", help="accept a suggested online match")
    ac.add_argument("track_id", type=int)
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: all PASS

- [ ] **Step 5: Checkpoint**: suggested message: `feat(cli): set-key, lookup, suggestions, accept`

---

### Task 9: Run it on the real library (with the user)

- [ ] **Step 1:** The user runs `.venv\Scripts\python.exe -m bpmmonster set-key <their key>` themselves (so the key never appears in the transcript), or sets `BPMMONSTER_GETSONGBPM_KEY`.
- [ ] **Step 2:** Run `python -m bpmmonster lookup --limit 10`, check the matches look right, then run `python -m bpmmonster lookup` for the rest (~231 tracks ≈ 5 min at 1.2 s/request; run it in the background).
- [ ] **Step 3:** Report: matched / suggestions / not found / errors; how many tracks now have `disagreement` or `triplet_relation`; `list --checks` count before vs after.
- [ ] **Step 4:** Re-run `python -m bpmmonster golden tests/golden/expected.csv`. Expected: Waschesalon → 139 and Porcelana → 132 now correct, if GetSongBPM has them. Report the new score honestly, including Blonde September.
- [ ] **Step 5:** Show the user `suggestions` and let them accept or ignore a few.
- [ ] **Step 6: Checkpoint**: suggested message: `chore: milestone 3 verified on real library`
