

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
