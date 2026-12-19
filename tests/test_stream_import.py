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
