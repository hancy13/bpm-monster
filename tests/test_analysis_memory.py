from bpmmonster.analysis import analyze as A


def test_workers_limited_by_free_memory():
    assert A.default_workers(free_gb=0.5) == 1
    assert A.default_workers(free_gb=2.4) == min(2, A.default_workers(free_gb=100))
    assert A.default_workers(free_gb=100) >= 1


def test_out_of_memory_is_transient():
    assert A.is_transient("MemoryError: Unable to allocate 98.8 MiB")
    assert A.is_transient("worker crashed: boom")
    assert not A.is_transient("LibsndfileError: unsupported format")
    assert not A.is_transient(None)


def test_out_of_memory_songs_get_a_second_go(monkeypatch):
    calls = []

    def fake_many(paths, workers=None, on_result=None):
        for p in paths:
            r = A.AnalysisResult(p, error="MemoryError: nope") if p == "big" else A.AnalysisResult(p, bpm=120.0)
            on_result(r)

    def fake_file(path):
        calls.append(path)
        return A.AnalysisResult(path, bpm=128.0)

    monkeypatch.setattr(A, "analyze_many", fake_many)
    monkeypatch.setattr(A, "analyze_file", fake_file)
    seen = []
    out = A.analyze_many_retrying(["a", "big"], on_result=seen.append)
    assert calls == ["big"]
    assert {r.path: r.bpm for r in out} == {"a": 120.0, "big": 128.0}
    assert all(not r.error for r in seen)


def test_memory_failed_tracks_are_picked_again(tmp_path):
    from bpmmonster.store import db, tracks as T
    conn = db.connect(tmp_path / "x.sqlite")
    with conn:
        conn.execute("INSERT INTO tracks (title, artist, path, file_hash, analyzed_hash, status, status_reason) "
                     "VALUES ('a','b','C:/a.flac','h','h','failed','MemoryError: Unable to allocate')")
        conn.execute("INSERT INTO tracks (title, artist, path, file_hash, analyzed_hash, status, status_reason) "
                     "VALUES ('c','d','C:/c.flac','h','h','failed','LibsndfileError: bad file')")
    assert [r["path"] for r in T.tracks_needing_analysis(conn)] == ["C:/a.flac"]
