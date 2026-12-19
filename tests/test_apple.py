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
