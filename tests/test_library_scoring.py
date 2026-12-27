

def test_best_next_pool_and_same_style(tmp_path):
    from bpmmonster import library as lib
    from bpmmonster.store import db, tracks as T
    from bpmmonster.model.values import Candidate, Source
    from bpmmonster.pipeline import resolve_track
    conn = db.connect(tmp_path / "x.sqlite")
    ids = []
    for i, (title, tags) in enumerate([("Me", "techno"), ("A", "techno"), ("B", "house"), ("C", "")]):
        with conn:
            tid = conn.execute("INSERT INTO tracks (title, artist, path) VALUES (?, ?, ?)",
                               (title, f"Artist {i}", f"C:/{title}.mp3")).lastrowid
            T.set_candidate(conn, tid, Candidate("bpm", "128.00", Source.MANUAL, 1.0))
            T.set_candidate(conn, tid, Candidate("key", "8A", Source.MANUAL, 1.0))
            if tags:
                T.set_tags(conn, tid, [tags])
            resolve_track(conn, tid)
        ids.append(tid)
    me, a, b, c = ids
    assert {n.row.id for n in lib.best_next(conn, me)} == {a, b, c}
    assert {n.row.id for n in lib.best_next(conn, me, pool={b, c})} == {b, c}
    assert {n.row.id for n in lib.best_next(conn, me, same_style=True)} == {a}
    assert lib.best_next(conn, c, same_style=True) == []


def test_style_words_split_genre_lists():
    from bpmmonster.library import style_words
    class R:  # minimal stand-in for TrackRow
        tags = ("Peak",)
        genre = "idm; Electronica, electronic"
    assert style_words(R()) == {"peak", "idm", "electronica", "electronic"}


def test_album_stored_for_streaming_and_backfilled_for_files(tmp_path, monkeypatch):
    from bpmmonster import pipeline
    from bpmmonster.importers import folder
    from bpmmonster.store import db, tracks as T
    conn = db.connect(tmp_path / "x.sqlite")
    with conn:
        sid, _ = T.upsert_meta_track(conn, "spotify", "sp1", "Song", "Artist", 200.0, None, "The Album")
        conn.execute("INSERT INTO tracks (title, artist, path) VALUES ('F', 'A', 'C:/f.mp3')")
    assert T.get_track(conn, sid)["album"] == "The Album"

    class Info:
        album = "From Tags"
    monkeypatch.setattr(folder, "read_file_info", lambda p: Info())
    assert pipeline.backfill_albums(conn) == 1
    assert conn.execute("SELECT album FROM tracks WHERE path = 'C:/f.mp3'").fetchone()[0] == "From Tags"


def test_search_score_matches_words_starts_accents_and_typos():
    from bpmmonster.library import search_score

    class R:
        def __init__(self, title, artist, album=None, genre=None, tags=()):
            self.title, self.artist, self.album, self.genre, self.tags = title, artist, album, genre, tags
    hung = R("Hung Up", "Madonna", "Confessions on a Dance Floor")
    rosa = R("Malamente", "ROSALÍA", genre="flamenco; pop")
    assert search_score("mad", hung) > 0              # start of a word
    assert search_score("up hung", hung) > 0          # any order
    assert search_score("madona", hung) > 0           # small typo
    assert search_score("confessions", hung) > 0      # album
    assert search_score("rosalia", rosa) > 0          # accents ignored
    assert search_score("flamenco", rosa) > 0         # genre
    assert search_score("madonna zzz", hung) == 0     # every word must match
    assert search_score("x", hung) == 0               # one letter: word starts only
    assert search_score("hung", hung) > search_score("madonna", hung)  # title ranks first


def test_insert_after_adds_or_moves(tmp_path):
    from bpmmonster.store import db, lists as LS
    conn = db.connect(tmp_path / "x.sqlite")
    with conn:
        ids = [conn.execute("INSERT INTO tracks (title, artist) VALUES (?, 'a')", (t,)).lastrowid for t in "ABCDE"]
    a, b, c, d, e = ids
    lid = LS.create_list(conn, "p", "playlist")
    LS.add_tracks(conn, lid, [a, b, c])
    LS.insert_after(conn, lid, a, e)          # new track goes after A
    assert LS.list_track_ids(conn, lid) == [a, e, b, c]
    LS.insert_after(conn, lid, a, c)          # existing track moves after A
    assert LS.list_track_ids(conn, lid) == [a, c, e, b]
    LS.insert_after(conn, lid, b, a)          # moving forwards works too
    assert LS.list_track_ids(conn, lid) == [c, e, b, a]
    LS.insert_after(conn, lid, None, d)       # no anchor: appended
    assert LS.list_track_ids(conn, lid) == [c, e, b, a, d]


def test_best_next_sorted_by_closest_bpm(tmp_path):
    from bpmmonster import library as lib
    from bpmmonster.store import db, tracks as T
    from bpmmonster.model.values import Candidate, Source
    from bpmmonster.pipeline import resolve_track
    conn = db.connect(tmp_path / "x.sqlite")
    ids = {}
    for title, bpm, key in [("Me", "128", "8A"), ("Same key", "132", "8A"), ("Clash", "128", "2B"),
                            ("Half", "64.5", "8A"), ("Near", "129.5", "3B"), ("Fits", "128", "9A")]:
        with conn:
            tid = conn.execute("INSERT INTO tracks (title, artist, path) VALUES (?, ?, ?)",
                               (title, title, f"C:/{title}.mp3")).lastrowid
            T.set_candidate(conn, tid, Candidate("bpm", bpm, Source.MANUAL, 1.0))
            T.set_candidate(conn, tid, Candidate("key", key, Source.MANUAL, 1.0))
            resolve_track(conn, tid)
        ids[title] = tid
    titles = lambda **k: [n.row.title for n in lib.best_next(conn, ids["Me"], pitch=False, **k)]
    assert titles(sort="bpm_key") == ["Fits", "Half", "Same key", "Clash", "Near"]  # clashing keys move down
    assert titles(sort="bpm") == ["Fits", "Clash", "Half", "Near", "Same key"]  # key ignored
    assert titles(sort="key") == ["Half", "Same key", "Fits", "Clash", "Near"]
    assert titles(sort="bpm", limit=1) == ["Fits"]  # sorted before the list is cut
    assert titles()[-1] != "Same key"


def test_rows_loaded_together_match_rows_loaded_one_by_one(tmp_path):
    from bpmmonster import library as lib
    from bpmmonster.store import db, tracks as T
    from bpmmonster.model.values import Candidate, Source
    from bpmmonster.pipeline import resolve_track
    conn = db.connect(tmp_path / "x.sqlite")
    ids = []
    with conn:
        for i in range(5):
            tid = conn.execute("INSERT INTO tracks (title, artist) VALUES (?, 'A')", (f"T{i}",)).lastrowid
            if i:  # the first has no values at all
                T.set_candidate(conn, tid, Candidate("bpm", f"{100 + i}.00", Source.MANUAL, 1.0))
                T.set_candidate(conn, tid, Candidate("key", "8A", Source.FILE_TAG, 0.7))
                T.set_tags(conn, tid, ["techno", "dark"][:i])
                resolve_track(conn, tid)
            ids.append(tid)
    values = T.values_for(conn, ids)
    for tid in ids:
        assert values[tid] == (T.get_resolved(conn, tid), T.get_candidates(conn, tid), T.get_tags(conn, tid))
    assert [r["id"] for r in T.get_tracks(conn, [ids[3], 999, ids[0]])] == [ids[3], ids[0]]

    seen = []
    conn.set_trace_callback(seen.append)
    rows = lib.track_rows(conn)
    lib.best_next(conn, ids[1])
    conn.set_trace_callback(None)
    assert len(rows) == 5 and len(seen) < 15  # doesn't grow with the library
