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


def test_needing_lookup_limited_to_ids_and_forced(tmp_path):
    from bpmmonster.store import db, lookups as L
    conn = db.connect(tmp_path / "x.sqlite")
    with conn:
        a = conn.execute("INSERT INTO tracks (title, artist) VALUES ('A', 'x')").lastrowid
        b = conn.execute("INSERT INTO tracks (title, artist) VALUES ('B', 'y')").lastrowid
        L.save_lookup(conn, a, "getsongbpm", L.LookupRecord("matched", 0.9))
    assert [r["id"] for r in L.tracks_needing_lookup(conn, "getsongbpm", [a, b])] == [b]
    assert [r["id"] for r in L.tracks_needing_lookup(conn, "getsongbpm", [a], force=True)] == [a]
    assert L.tracks_needing_lookup(conn, "getsongbpm", []) == []


def test_needing_analysis_forced_for_selected(tmp_path):
    from bpmmonster.store import db, tracks as T
    conn = db.connect(tmp_path / "x.sqlite")
    with conn:
        a = conn.execute("INSERT INTO tracks (title, artist, path, file_hash, analyzed_hash) "
                         "VALUES ('A','x','C:/a.mp3','h','h')").lastrowid
        cloud = conn.execute("INSERT INTO tracks (title, artist) VALUES ('B','y')").lastrowid
    assert T.tracks_needing_analysis(conn) == []
    assert [r["id"] for r in T.tracks_needing_analysis(conn, [a, cloud], force=True)] == [a]
