# BPM Monster — Milestone 6: Streaming imports (Apple Music XML, Spotify) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Commits:** the user commits and pushes when they ask. Don't commit; report a suggested message at each Checkpoint.
>
> **Secrets:** the Spotify client ID is not secret (PKCE has no client secret). Tokens live only in the per-user `settings.json`, never in the repo, logs or chat. Tests use fake tokens.

**Goal:** Import playlists from an Apple Music / iTunes library XML and from Spotify (OAuth PKCE login with the user's own free Spotify developer app) into the sidebar as imported sources. Tracks with a local file become 🎵 and are analysed. The others become ☁️ and get BPM/key from the GetSongBPM lookup. Spotify playlists can be re-synced. Imported tracks work in the table, scoring and mixes like any other.

**Architecture:**
- `importers/apple.py` parses the XML with `plistlib` (pure).
- `importers/spotify.py` holds the PKCE helpers, a loopback callback server, and an `httpx` client with token refresh and paging. It's pure apart from HTTP, and tested with `httpx.MockTransport`.
- `store/sources.py` (an extension of `lists.py`) adds a `source_tracks` table, so Apple and Spotify sources keep their own ordered track lists. Folder sources keep using the path prefix.
- `store/tracks.py` gains `upsert_meta_track` for ☁️ tracks keyed by `spotify_id` / `apple_id`.
- `pipeline.py` gains `import_apple` / `import_spotify_playlist`. These return a report, and ☁️ tracks are left for `lookup_pending`.
- UI: the Spotify and Apple Music XML buttons open small dialogs (connect, pick playlists), and the import runs as a background job followed by an automatic online lookup of the new tracks. Imported sources get a right-click Re-sync (Spotify) or Re-import (Apple).

**Tech Stack:** existing (`plistlib`, `http.server`, `hashlib`, `secrets` from the standard library; `httpx`).

**Spec refs:** [docs/spec.md](../spec.md) §9, §10.

---

## Known limits (tell the user)

- **Coverage:** GetSongBPM found 9% of the local library. Most ☁️ tracks will have **no BPM** until the user types one or adds the audio file, and tracks without a BPM can't go into mixes. The UI says how many imported tracks still lack a BPM.
- **Spotify developer mode:** the user registers a free app at developer.spotify.com, adds the redirect URI `http://127.0.0.1:8765/callback`, and pastes the **Client ID** into Settings. Dev-mode apps can read the user's own and followed playlists. Spotify-curated/algorithmic playlists may be blocked by Spotify's current policy. **Re-check Spotify's Web API terms and endpoints at the start of Task 4** (spec §9). If an endpoint used below has changed, adapt it and note it in the report.
- **Matching across sources:** a ☁️ Spotify track and the same song as a local file stay separate rows in v1. Linking them is a v2 item.

---

## File structure

```
src/bpmmonster/store/db.py             (modify) source_tracks table, sources.meta column; user_version 6
src/bpmmonster/store/tracks.py         (modify) upsert_meta_track
src/bpmmonster/store/lists.py          (modify) set_source_tracks, source_track_ids for apple/spotify, source meta
src/bpmmonster/importers/apple.py      AppleTrack, ApplePlaylist, AppleLibrary, parse_library
src/bpmmonster/importers/spotify.py    pkce_pair, auth_url, wait_for_code, SpotifyClient, SpotifyTrack, SpotifyPlaylist
src/bpmmonster/settings.py             (modify) spotify_client_id, spotify_tokens (get/set/clear)
src/bpmmonster/pipeline.py             (modify) import_apple, import_spotify_playlist, ImportStreamReport
src/bpmmonster/ui/jobs.py              (modify) apple_job, spotify_job (import, then analyse files + lookup)
src/bpmmonster/ui/import_dialogs.py    PlaylistPicker, SpotifyConnectDialog
src/bpmmonster/ui/main_window.py       (modify) Spotify/Apple buttons, re-sync, banner for tracks without BPM
src/bpmmonster/ui/sidebar.py           (modify) apple/spotify tiles + subtitles, Re-sync menu
src/bpmmonster/ui/settings_dialog.py   (modify) Spotify Client ID field + Disconnect
tests/test_apple.py, test_spotify.py, test_stream_import.py, test_store.py (extend), test_ui_smoke.py (extend)
```

---

### Task 1: Store: metadata-only tracks and source track lists

**Files:** Modify `src/bpmmonster/store/db.py`, `tracks.py`, `lists.py`; Test: append to `tests/test_store.py` and `tests/test_lists.py`

- [ ] **Step 1: Failing tests**

Append to `tests/test_store.py`:

```python
def test_upsert_meta_track(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    tid, how = T.upsert_meta_track(conn, "spotify", "sp1", "Bruja", "Artist A", 201.5, None)
    assert how == "added"
    again, how2 = T.upsert_meta_track(conn, "spotify", "sp1", "Bruja (Remastered)", "Artist A", 201.5, "Reggaeton")
    assert (again, how2) == (tid, "updated")
    row = T.get_track(conn, tid)
    assert row["path"] is None and row["spotify_id"] == "sp1"
    assert row["title"] == "Bruja (Remastered)" and row["genre"] == "Reggaeton"
    import pytest
    with pytest.raises(ValueError):
        T.upsert_meta_track(conn, "tidal", "x", "t", "a", None, None)
```

Append to `tests/test_lists.py`:

```python
def test_streaming_source_keeps_its_own_order(conn):
    c, (a, b, cc), _ = conn
    sid = LS.add_source(c, "spotify", "playlist:abc", "Steroids")
    LS.set_source_tracks(c, sid, [cc, a])
    assert LS.source_track_ids(c, sid) == [cc, a]
    LS.set_source_meta(c, sid, {"snapshot": "s1"})
    assert LS.source_meta(c, sid) == {"snapshot": "s1"}
    src = LS.all_sources(c)[0]
    assert (src.kind, src.name, src.count) == ("spotify", "Steroids", 2)
    LS.remove_source(c, sid)
    assert LS.source_track_ids(c, sid) == []
```

- [ ] **Step 2:** Run both files. Expected: FAIL.

- [ ] **Step 3: Implement.**

`db.py`: add the table, add the column for existing databases, and bump the version. SQLite has no `ADD COLUMN IF NOT EXISTS`, so in `connect()`, after `executescript(SCHEMA)`, add:

```python
    cols = {r[1] for r in conn.execute("PRAGMA table_info(sources)")}
    if "meta" not in cols:
        conn.execute("ALTER TABLE sources ADD COLUMN meta TEXT NOT NULL DEFAULT '{}'")
        conn.commit()
```

And in SCHEMA, before the `PRAGMA user_version` line, add:

```sql
CREATE TABLE IF NOT EXISTS source_tracks (
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  PRIMARY KEY (source_id, track_id)
);
PRAGMA user_version = 6;
```

Also add `meta TEXT NOT NULL DEFAULT '{}'` to the `sources` CREATE statement, for fresh databases.

`tracks.py`:

```python
META_ID_COLUMNS = {"spotify": "spotify_id", "apple": "apple_id"}


def upsert_meta_track(conn: sqlite3.Connection, kind: str, ext_id: str, title: str, artist: str,
                      duration: float | None, genre: str | None) -> tuple[int, str]:
    """A track known from a streaming service. Returns (track_id, 'added' | 'updated')."""
    col = META_ID_COLUMNS.get(kind)
    if col is None:
        raise ValueError(f"unknown streaming source {kind!r}")
    row = conn.execute(f"SELECT id FROM tracks WHERE {col} = ?", (ext_id,)).fetchone()
    if row:
        conn.execute("UPDATE tracks SET title = ?, artist = ?, duration = COALESCE(?, duration), "
                     "genre = COALESCE(?, genre) WHERE id = ?", (title, artist, duration, genre, row["id"]))
        return row["id"], "updated"
    cur = conn.execute(f"INSERT INTO tracks (title, artist, duration, genre, {col}) VALUES (?, ?, ?, ?, ?)",
                       (title, artist, duration, genre, ext_id))
    return cur.lastrowid, "added"
```

`lists.py`: add `set_source_tracks`, `source_meta` and `set_source_meta`. Make `source_track_ids` read `source_tracks` for non-folder kinds, keep the prefix logic for folders, and make `all_sources` count both:

```python
def set_source_tracks(conn: sqlite3.Connection, source_id: int, track_ids: list[int]) -> None:
    with conn:
        conn.execute("DELETE FROM source_tracks WHERE source_id = ?", (source_id,))
        conn.executemany("INSERT OR IGNORE INTO source_tracks (source_id, track_id, position) VALUES (?, ?, ?)",
                         [(source_id, t, i) for i, t in enumerate(track_ids)])


def source_meta(conn: sqlite3.Connection, source_id: int) -> dict:
    import json
    row = conn.execute("SELECT meta FROM sources WHERE id = ?", (source_id,)).fetchone()
    return json.loads(row[0]) if row and row[0] else {}


def set_source_meta(conn: sqlite3.Connection, source_id: int, meta: dict) -> None:
    import json
    with conn:
        conn.execute("UPDATE sources SET meta = ? WHERE id = ?", (json.dumps(meta), source_id))
```

In `source_track_ids`, replace `if s is None or s["kind"] != "folder": return []` with:

```python
    if s is None:
        return []
    if s["kind"] != "folder":
        return [r[0] for r in conn.execute(
            "SELECT track_id FROM source_tracks WHERE source_id = ? ORDER BY position", (source_id,))]
```

- [ ] **Step 4:** Run `.venv/Scripts/python.exe -m pytest -q`. Expected: all PASS.
- [ ] **Step 5: Checkpoint**: `feat(store): metadata-only tracks and ordered streaming sources`

---

### Task 2: Apple Music / iTunes XML parser

**Files:** Create `src/bpmmonster/importers/apple.py`; Test: `tests/test_apple.py`

The library XML is an Apple plist with `Tracks` (a dict keyed by Track ID: `Name`, `Artist`, `Total Time` in ms, `Genre`, `BPM`, `Location` as a `file://` URL, `Persistent ID`) and `Playlists` (a list of `Name`, `Playlist Persistent ID`, `Playlist Items` → `Track ID`, plus flags `Master`, `Distinguished Kind`, `Folder`, `Smart Info`).

- [ ] **Step 1: Failing tests**

```python
# tests/test_apple.py
import plistlib

from bpmmonster.importers.apple import parse_library


def write_xml(path, music_file):
    data = {
        "Tracks": {
            "101": {"Track ID": 101, "Name": "Bruja", "Artist": "Artist A", "Total Time": 201000,
                    "Genre": "Reggaeton", "BPM": 96, "Persistent ID": "AAA1",
                    "Location": music_file.as_uri()},
            "102": {"Track ID": 102, "Name": "Cloud Only", "Artist": "Artist B", "Persistent ID": "AAA2"},
        },
        "Playlists": [
            {"Name": "Library", "Master": True, "Playlist Items": [{"Track ID": 101}, {"Track ID": 102}]},
            {"Name": "Music", "Distinguished Kind": 4, "Playlist Items": [{"Track ID": 101}]},
            {"Name": "Old faves", "Playlist Persistent ID": "PL1",
             "Playlist Items": [{"Track ID": 102}, {"Track ID": 101}]},
            {"Name": "A folder", "Folder": True, "Playlist Persistent ID": "F1"},
        ],
    }
    path.write_bytes(plistlib.dumps(data))


def test_parse_tracks_and_playlists(tmp_path):
    song = tmp_path / "Música" / "bruja song.mp3"
    song.parent.mkdir()
    song.write_bytes(b"x")
    xml = tmp_path / "Library.xml"
    write_xml(xml, song)
    lib = parse_library(xml)
    t = lib.tracks[101]
    assert (t.title, t.artist, t.duration, t.genre, t.bpm) == ("Bruja", "Artist A", 201.0, "Reggaeton", 96.0)
    assert t.path == str(song.resolve())            # file:// URL decoded, accents and spaces kept
    assert lib.tracks[102].path is None
    assert [p.name for p in lib.playlists] == ["Old faves"]   # master, built-in kinds and folders skipped
    assert lib.playlists[0].track_ids == [102, 101]
    assert lib.playlists[0].persistent_id == "PL1"


def test_missing_file_is_cloud_only(tmp_path):
    xml = tmp_path / "Library.xml"
    write_xml(xml, tmp_path / "gone.mp3")
    assert parse_library(xml).tracks[101].path is None
```

- [ ] **Step 2:** Run it. Expected: FAIL.

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/importers/apple.py
"""Apple Music / iTunes library XML (File → Library → Export Library)."""
from __future__ import annotations

import plistlib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname


@dataclass(frozen=True)
class AppleTrack:
    track_id: int
    persistent_id: str
    title: str
    artist: str
    duration: float | None
    genre: str | None
    bpm: float | None
    path: str | None          # local file that exists right now, else None (☁️)


@dataclass(frozen=True)
class ApplePlaylist:
    name: str
    persistent_id: str
    track_ids: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class AppleLibrary:
    tracks: dict[int, AppleTrack]
    playlists: list[ApplePlaylist]


def _local_path(location: str | None) -> str | None:
    if not location or not location.startswith("file:"):
        return None
    u = urlparse(location)
    raw = url2pathname(unquote(u.path))
    if u.netloc and u.netloc != "localhost":      # UNC path on Windows
        raw = f"\\\\{u.netloc}{raw}"
    p = Path(raw)
    return str(p.resolve()) if p.exists() else None


def parse_library(xml_path: str | Path) -> AppleLibrary:
    with open(xml_path, "rb") as fh:
        data = plistlib.load(fh)
    tracks = {}
    for t in data.get("Tracks", {}).values():
        tid = int(t["Track ID"])
        ms = t.get("Total Time")
        tracks[tid] = AppleTrack(
            track_id=tid, persistent_id=str(t.get("Persistent ID", tid)),
            title=t.get("Name", "") or "", artist=t.get("Artist", "") or t.get("Album Artist", "") or "",
            duration=ms / 1000.0 if ms else None, genre=t.get("Genre"),
            bpm=float(t["BPM"]) if t.get("BPM") else None, path=_local_path(t.get("Location")))
    playlists = []
    for p in data.get("Playlists", []):
        if p.get("Master") or p.get("Distinguished Kind") or p.get("Folder"):
            continue
        ids = [int(i["Track ID"]) for i in p.get("Playlist Items", []) if int(i["Track ID"]) in tracks]
        playlists.append(ApplePlaylist(p.get("Name", "Playlist"), str(p.get("Playlist Persistent ID", "")), ids))
    return AppleLibrary(tracks, playlists)
```

- [ ] **Step 4:** Run `tests/test_apple.py`. Expected: PASS.
- [ ] **Step 5: Checkpoint**: `feat(importers): Apple Music / iTunes library XML`

---

### Task 3: Import streaming sources into the library

**Files:** Modify `src/bpmmonster/pipeline.py`; Test: `tests/test_stream_import.py`

`import_apple(conn, xml_path, playlist_ids)` handles each chosen playlist:
- Tracks with a local path are read with `read_file_info` and stored with `upsert_file_track` (🎵, analysed later by `analyze_pending`). A tag BPM from the XML becomes a `file_tag` candidate at confidence 0.5.
- Other tracks go through `upsert_meta_track("apple", persistent_id, …)`.
- A source `kind="apple", location=f"{xml}#{playlist_pid}", name=playlist name` is added, and its `source_tracks` are set in order.
- Then each touched track is resolved.

`import_spotify_playlist(conn, playlist, tracks)` stores tracks with `upsert_meta_track("spotify", id, …)`, creates or updates the source `kind="spotify", location=f"playlist:{id}"`, saves `{"snapshot": playlist.snapshot_id}` in its meta, and sets the order.

- [ ] **Step 1: Failing tests**

```python
# tests/test_stream_import.py
from conftest import click_track
from test_apple import write_xml

from bpmmonster import library as lib
from bpmmonster.importers.spotify import SpotifyPlaylist, SpotifyTrack
from bpmmonster.pipeline import import_apple, import_spotify_playlist
from bpmmonster.store import lists as LS
from bpmmonster.store.db import connect


def test_import_apple(tmp_path, write_wav):
    song = tmp_path / "m" / "bruja.wav"
    write_wav(song, click_track(96.0, secs=4))
    xml = tmp_path / "Library.xml"
    write_xml(xml, song)
    conn = connect(tmp_path / "lib.sqlite")
    rep = import_apple(conn, xml, ["PL1"])
    assert (rep.playlists, rep.files, rep.cloud) == (1, 1, 1)
    src = LS.all_sources(conn)[0]
    assert (src.kind, src.name, src.count) == ("apple", "Old faves", 2)
    rows = lib.track_rows(conn, view=lib.View("source", src.id))
    assert [r.title for r in rows] == ["Cloud Only", "Bruja"]           # playlist order
    assert [r.has_audio for r in rows] == [False, True]
    assert rows[1].bpm == "96.00"                                       # XML BPM as a file_tag candidate
    again = import_apple(conn, xml, ["PL1"])                            # re-import: no duplicates
    assert again.added == 0 and len(lib.track_rows(conn)) == 2


def test_import_spotify_playlist(tmp_path):
    conn = connect(tmp_path / "lib.sqlite")
    pl = SpotifyPlaylist("abc", "Steroids", "snap1", 2, "me")
    tracks = [SpotifyTrack("t1", "Bruja", "Artist A", 201.0), SpotifyTrack("t2", "Hung Up", "Madonna", 337.0)]
    rep = import_spotify_playlist(conn, pl, tracks)
    assert rep.added == 2
    src = LS.all_sources(conn)[0]
    assert (src.kind, src.name, src.count) == ("spotify", "Steroids", 2)
    assert LS.source_meta(conn, src.id)["snapshot"] == "snap1"
    rep2 = import_spotify_playlist(conn, SpotifyPlaylist("abc", "Steroids", "snap2", 1, "me"), tracks[:1])
    assert rep2.added == 0 and LS.all_sources(conn)[0].count == 1       # re-sync follows the playlist
```

- [ ] **Step 2:** Run it. Expected: FAIL. `importers.spotify` doesn't exist yet. Create a minimal `importers/spotify.py` with just the two dataclasses from Task 4, Step 3 now, so this test only depends on them.

- [ ] **Step 3: Implement** (append to `pipeline.py`):

```python
@dataclass
class StreamImportReport:
    playlists: int = 0
    files: int = 0
    cloud: int = 0
    added: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)


def import_apple(conn: sqlite3.Connection, xml_path, playlist_ids: list[str]) -> StreamImportReport:
    from bpmmonster.importers.apple import parse_library
    from bpmmonster.importers.folder import read_file_info
    from bpmmonster.store import lists as LS
    lib_ = parse_library(xml_path)
    rep = StreamImportReport()
    wanted = [p for p in lib_.playlists if p.persistent_id in set(playlist_ids)]
    touched: set[int] = set()
    for p in wanted:
        ids = []
        for apple_id in p.track_ids:
            t = lib_.tracks[apple_id]
            with conn:
                if t.path:
                    try:
                        info = read_file_info(t.path)
                    except Exception as exc:  # unreadable file: keep it as metadata only
                        rep.failed.append((t.path, f"{type(exc).__name__}: {exc}"))
                        tid, how = T.upsert_meta_track(conn, "apple", t.persistent_id, t.title, t.artist,
                                                       t.duration, t.genre)
                        rep.cloud += 1
                    else:
                        tid, how = T.upsert_file_track(conn, info)
                        rep.files += 1
                        if t.bpm:
                            T.set_candidate(conn, tid, Candidate("bpm", f"{t.bpm:.2f}", Source.FILE_TAG, 0.5))
                else:
                    tid, how = T.upsert_meta_track(conn, "apple", t.persistent_id, t.title, t.artist,
                                                   t.duration, t.genre)
                    rep.cloud += 1
            rep.added += how == "added"
            ids.append(tid)
            touched.add(tid)
        sid = LS.add_source(conn, "apple", f"{Path(xml_path).resolve()}#{p.persistent_id}", p.name)
        LS.set_source_tracks(conn, sid, ids)
        rep.playlists += 1
    with conn:
        for tid in touched:
            resolve_track(conn, tid)
    return rep


def import_spotify_playlist(conn: sqlite3.Connection, playlist, tracks) -> StreamImportReport:
    from bpmmonster.store import lists as LS
    rep = StreamImportReport(playlists=1)
    ids = []
    with conn:
        for t in tracks:
            tid, how = T.upsert_meta_track(conn, "spotify", t.id, t.title, t.artist, t.duration, None)
            rep.added += how == "added"
            rep.cloud += 1
            ids.append(tid)
    sid = LS.add_source(conn, "spotify", f"playlist:{playlist.id}", playlist.name)
    with conn:
        conn.execute("UPDATE sources SET name = ? WHERE id = ?", (playlist.name, sid))
    LS.set_source_tracks(conn, sid, ids)
    LS.set_source_meta(conn, sid, {"snapshot": playlist.snapshot_id, "playlist_id": playlist.id})
    with conn:
        for tid in ids:
            resolve_track(conn, tid)
    return rep
```

If they aren't already imported at the top of `pipeline.py`, add `from dataclasses import dataclass, field`, `from pathlib import Path`, `Candidate` and `Source`.

The first test needs the stored BPM to resolve to "96.00". A `file_tag` candidate alone may be flagged low_confidence, but it still resolves to 96.00, and the assertion only checks the value.

- [ ] **Step 4:** Run `tests/test_stream_import.py`. Expected: PASS.
- [ ] **Step 5: Checkpoint**: `feat: import Apple Music and Spotify playlists into the library`

---

### Task 4: Spotify client (PKCE, callback, API)

**Files:** Complete `src/bpmmonster/importers/spotify.py`; Modify `src/bpmmonster/settings.py`; Test: `tests/test_spotify.py`

**Step 0:** Check Spotify's current Web API docs: the authorization code with PKCE flow, the redirect URI rules (loopback must be `http://127.0.0.1:<port>`, not `localhost`), the `GET /v1/me/playlists` endpoint, and the playlist items endpoint (`GET /v1/playlists/{id}/tracks` or its newer replacement). Scopes are `playlist-read-private playlist-read-collaborative`. Adapt endpoint names if they changed. Report what was verified.

- [ ] **Step 1: Failing tests**

```python
# tests/test_spotify.py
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
                                                        "tracks": {"total": 3}, "owner": {"display_name": "me"}}],
                                             "next": "https://api.spotify.com/v1/me/playlists?offset=50&limit=50"})
        return httpx.Response(200, json={"items": [{"id": "p2", "name": "Two", "snapshot_id": "t",
                                                    "tracks": {"total": 1}, "owner": {"display_name": "x"}}],
                                         "next": None})
    c, _ = make_client(handler)
    assert [p.name for p in c.playlists()] == ["One", "Two"]


def test_playlist_tracks_skip_local_and_episodes():
    def handler(req):
        return httpx.Response(200, json={"items": [
            {"track": {"id": "t1", "name": "Bruja", "type": "track", "duration_ms": 201000, "is_local": False,
                       "artists": [{"name": "A"}, {"name": "B"}]}},
            {"track": {"id": None, "name": "My mp3", "type": "track", "is_local": True, "artists": []}},
            {"track": {"id": "e1", "name": "Podcast", "type": "episode", "artists": []}},
            {"track": None},
        ], "next": None})
    c, _ = make_client(handler)
    tracks = c.playlist_tracks("p1")
    assert tracks == [S.SpotifyTrack("t1", "Bruja", "A, B", 201.0)]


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
```

Also append to `tests/test_settings.py`:

```python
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
```

- [ ] **Step 2:** Run both. Expected: FAIL.

- [ ] **Step 3: Implement**

```python
# src/bpmmonster/importers/spotify.py
"""Spotify: OAuth PKCE login (user's own developer app) and playlist reading."""
from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

AUTH = "https://accounts.spotify.com/authorize"
TOKEN = "https://accounts.spotify.com/api/token"
API = "https://api.spotify.com/v1"
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
SCOPES = "playlist-read-private playlist-read-collaborative"


class SpotifyError(Exception):
    pass


@dataclass(frozen=True)
class SpotifyPlaylist:
    id: str
    name: str
    snapshot_id: str
    total: int
    owner: str


@dataclass(frozen=True)
class SpotifyTrack:
    id: str
    title: str
    artist: str
    duration: float | None


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def auth_url(client_id: str, challenge: str, state: str, port: int = PORT) -> str:
    return AUTH + "?" + urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": f"http://127.0.0.1:{port}/callback",
        "code_challenge_method": "S256", "code_challenge": challenge, "state": state, "scope": SCOPES})


def wait_for_code(state: str, port: int = PORT, timeout: float = 180) -> str:
    """Serve one request on the loopback redirect and return the auth code."""
    box: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if urlparse(self.path).path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            box.update({k: v[0] for k, v in q.items()})
            ok = q.get("state", [""])[0] == state and "code" in q
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = "BPM Monster is connected to Spotify. You can close this tab." if ok else \
                  "Spotify login failed. Go back to BPM Monster and try again."
            self.wfile.write(f"<html><body style='font-family:sans-serif'><p>{msg}</p></body></html>".encode())

        def log_message(self, *args):  # keep the console quiet (and codes out of logs)
            pass

    server = HTTPServer(("127.0.0.1", port), Handler)
    server.timeout = 0.5
    deadline = time.monotonic() + timeout
    try:
        while not box and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if not box:
        raise SpotifyError("timed out waiting for the Spotify login")
    if box.get("state") != state:
        raise SpotifyError("login state didn't match; please try again")
    if "error" in box or "code" not in box:
        raise SpotifyError(f"Spotify login was cancelled ({box.get('error', 'no code')})")
    return box["code"]


def exchange_code(client_id: str, code: str, verifier: str, port: int = PORT,
                  transport: httpx.BaseTransport | None = None) -> dict:
    with httpx.Client(transport=transport, timeout=20) as http:
        r = http.post(TOKEN, data={"grant_type": "authorization_code", "code": code,
                                   "redirect_uri": f"http://127.0.0.1:{port}/callback",
                                   "client_id": client_id, "code_verifier": verifier})
    if r.status_code != 200:
        raise SpotifyError(f"token exchange failed ({r.status_code})")
    d = r.json()
    return {"access_token": d["access_token"], "refresh_token": d.get("refresh_token"),
            "expires_at": time.time() + d.get("expires_in", 3600) - 60}


class SpotifyClient:
    def __init__(self, client_id: str, tokens: dict, on_tokens: Callable[[dict], None],
                 transport: httpx.BaseTransport | None = None):
        self.client_id = client_id
        self.tokens = dict(tokens)
        self.on_tokens = on_tokens
        self.http = httpx.Client(transport=transport, timeout=20)
        self._lock = threading.Lock()

    def _refresh(self) -> None:
        r = self.http.post(TOKEN, data={"grant_type": "refresh_token", "refresh_token": self.tokens["refresh_token"],
                                        "client_id": self.client_id})
        if r.status_code != 200:
            raise SpotifyError("Spotify login expired; connect again in Settings")
        d = r.json()
        self.tokens.update(access_token=d["access_token"], expires_at=time.time() + d.get("expires_in", 3600) - 60)
        if d.get("refresh_token"):
            self.tokens["refresh_token"] = d["refresh_token"]
        self.on_tokens(dict(self.tokens))

    def _get(self, url: str, params: dict | None = None) -> dict:
        with self._lock:
            if time.time() >= self.tokens.get("expires_at", 0):
                self._refresh()
        for attempt in range(3):
            r = self.http.get(url, params=params, headers={"Authorization": f"Bearer {self.tokens['access_token']}"})
            if r.status_code == 429:
                time.sleep(min(10, int(r.headers.get("Retry-After", "1"))))
                continue
            if r.status_code == 401 and attempt == 0 and self.tokens.get("refresh_token"):
                self._refresh()
                continue
            if r.status_code != 200:
                raise SpotifyError(f"Spotify returned {r.status_code} for {urlparse(url).path}")
            return r.json()
        raise SpotifyError("Spotify is rate-limiting; try again in a minute")

    def _pages(self, url: str, params: dict):
        data = self._get(url, params)
        while True:
            yield from data.get("items", [])
            if not data.get("next"):
                return
            data = self._get(data["next"])

    def playlists(self) -> list[SpotifyPlaylist]:
        return [SpotifyPlaylist(p["id"], p.get("name", ""), p.get("snapshot_id", ""),
                                (p.get("tracks") or {}).get("total", 0),
                                (p.get("owner") or {}).get("display_name", ""))
                for p in self._pages(f"{API}/me/playlists", {"limit": 50}) if p]

    def playlist_tracks(self, playlist_id: str) -> list[SpotifyTrack]:
        out = []
        for item in self._pages(f"{API}/playlists/{playlist_id}/tracks", {"limit": 100}):
            t = (item or {}).get("track")
            if not t or t.get("type") != "track" or t.get("is_local") or not t.get("id"):
                continue
            artists = ", ".join(a["name"] for a in t.get("artists", []) if a.get("name"))
            ms = t.get("duration_ms")
            out.append(SpotifyTrack(t["id"], t.get("name", ""), artists, ms / 1000.0 if ms else None))
        return out
```

`settings.py`:

```python
def spotify_client_id() -> str | None:
    return (load().get("spotify_client_id") or "").strip() or None


def set_spotify_client_id(cid: str) -> None:
    data = load()
    data["spotify_client_id"] = cid.strip()
    save(data)


def spotify_tokens() -> dict | None:
    return load().get("spotify_tokens") or None


def set_spotify_tokens(tokens: dict) -> None:
    data = load()
    data["spotify_tokens"] = tokens
    save(data)


def clear_spotify_tokens() -> None:
    data = load()
    data.pop("spotify_tokens", None)
    save(data)
```

- [ ] **Step 4:** Run `tests/test_spotify.py` and `tests/test_settings.py`. Expected: PASS. The callback tests bind ports 8798 and 8799; if one is busy, pick another free port in the test.
- [ ] **Step 5: Checkpoint**: `feat(importers): Spotify PKCE login and playlist reading`

---

### Task 5: UI

**Files:** Create `src/bpmmonster/ui/import_dialogs.py`; Modify `jobs.py`, `main_window.py`, `sidebar.py`, `settings_dialog.py`; Test: append to `tests/test_ui_smoke.py`

Behaviour:
- **Apple Music XML** button: a file dialog for `*.xml` → `parse_library`. Then `PlaylistPicker` opens: a checkable list of playlists with their track counts, a filter box, and select all/none. On OK, run `apple_job(xml, ids)`. That runs `import_apple`, then `analyze_pending` for any new 🎵 files, then `lookup_pending` with GetSongBPM if a key is set (skipped quietly otherwise). It reports, e.g., "Imported 3 playlists: 120 files, 80 cloud · 61 still need a BPM".
- **Spotify** button:
  - If there's no client ID, open `SpotifyConnectDialog`. It explains the 4 steps:
    1. Open developer.spotify.com/dashboard.
    2. Create an app (any name; tick "Web API").
    3. Add the redirect URI `http://127.0.0.1:8765/callback`.
    4. Copy the Client ID here.
  - The dialog has a Client ID field and a "Connect" button. Connect runs PKCE: `QDesktopServices.openUrl(auth_url)`, then `wait_for_code` in a background thread (`JobRunner` with a job that also calls `exchange_code` and saves the tokens), then closes.
  - Once connected, fetch the playlists in a background job and show `PlaylistPicker` (name, owner, track count). Already-imported playlists are pre-ticked and labelled "imported".
  - On OK, run `spotify_job(ids)`. For each playlist it calls `playlist_tracks` and `import_spotify_playlist`, then `lookup_pending` for the new tracks.
- **Sidebar:**
  - Apple sources use the `apple` tile, with subtitle "Imported · Apple Music XML · N tracks".
  - Spotify sources use the `spotify` tile, with subtitle "Imported · Spotify · synced <date>". Store the sync date in the source meta as `"synced": ISO date`.
  - Right-click: **Re-sync** (Spotify, re-fetches that playlist and skips it if the `snapshot_id` is unchanged), **Re-import** (Apple, re-parses the same XML path), **Remove from sidebar**.
- **Settings dialog:** a Spotify Client ID field and a **Disconnect Spotify** button (clears the tokens).
- **Track table:** ☁️ tracks without a BPM show "–" (already the case). In a streaming source view, the count label adds " · N without BPM", and the tooltip suggests adding the audio file or typing the BPM.

- [ ] **Step 1: Failing smoke test** (no network or browser: it calls the import functions directly and checks the UI reflects them)

```python
def test_streaming_sources_show_in_sidebar(tmp_path, qtbot):
    from bpmmonster.importers.spotify import SpotifyPlaylist, SpotifyTrack
    from bpmmonster.pipeline import import_spotify_playlist
    from bpmmonster.store import lists as LS
    from bpmmonster.ui.import_dialogs import PlaylistPicker
    db, a = make_db(tmp_path)
    win = MainWindow(db)
    qtbot.addWidget(win)
    import_spotify_playlist(win.conn, SpotifyPlaylist("abc", "Steroids", "s1", 1, "me"),
                            [SpotifyTrack("t1", "Bruja", "Artist A", 201.0)])
    win.sidebar.reload()
    sid = next(s.id for s in LS.all_sources(win.conn) if s.kind == "spotify")
    win.sidebar.select(lib.View("source", sid))
    assert win.view_title.text() == "Steroids"
    assert win.proxy.rowCount() == 1
    assert "without BPM" in win.count_label.text()

    picker = PlaylistPicker([("p1", "One · 3 tracks", False), ("p2", "Two · 1 track", True)])
    qtbot.addWidget(picker)
    assert picker.selected_ids() == ["p2"]
    picker.set_all(True)
    assert picker.selected_ids() == ["p1", "p2"]
    win.close()
```

`PlaylistPicker(items: list[tuple[id, label, checked]], title="Choose playlists")` exposes `selected_ids()` and `set_all(bool)`.

- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Implement the dialogs, jobs and wiring described above. `apple_job` and `spotify_job` follow the existing `Job` shape `(conn, progress) -> str`. The Spotify client inside a job saves refreshed tokens through `settings.set_spotify_tokens`. Never print or log tokens or codes.
- [ ] **Step 4:** Run `.venv/Scripts/python.exe -m pytest -q`. Expected: all PASS. Take an offscreen screenshot (copy the real DB first, never modify it). Set `QT_QPA_FONTDIR=C:/Windows/Fonts`. After running `import_spotify_playlist` with fake data on the copy, check the sidebar tile, the subtitle and the "without BPM" note.
- [ ] **Step 5: Checkpoint**: `feat(ui): import Apple Music XML and Spotify playlists, re-sync`

---

### Task 6: Try it (with the user)

- [ ] **Apple Music on the Mac or PC:** File → Library → Export Library… → choose the XML in BPM Monster, then pick a playlist. Check that local files show 🎵 and get analysed, and cloud tracks show ☁️ and get looked up.
- [ ] **Spotify:** the user registers the developer app (they paste the Client ID themselves), clicks Connect, logs in in the browser, picks "Steroids" and imports it. Check the BPMs that GetSongBPM finds, then Re-sync after changing the playlist in Spotify.
- [ ] Build a mix with an imported playlist as the pool. Check that ☁️ tracks without a BPM are skipped and the notes say so.
