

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
