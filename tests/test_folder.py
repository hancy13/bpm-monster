from conftest import tone
from bpmmonster.importers.folder import fingerprint, read_file_info, scan_folder


def test_scan_finds_audio_recursively_and_skips_other_files(tmp_path, write_wav):
    write_wav(tmp_path / "DJ X - Song Y.wav", tone([440.0], secs=1))
    write_wav(tmp_path / "sub" / "Solo.wav", tone([330.0], secs=1))
    (tmp_path / "notes.txt").write_text("hi")
    infos, failures = scan_folder(tmp_path)
    assert failures == []
    assert sorted(i.title for i in infos) == ["Solo", "Song Y"]
    song = next(i for i in infos if i.title == "Song Y")
    assert song.artist == "DJ X"
    assert song.duration is not None and abs(song.duration - 1.0) < 0.05
    assert len(song.file_hash) == 40


def test_fingerprint_stable_and_content_based(tmp_path, write_wav):
    a = write_wav(tmp_path / "a.wav", tone([440.0], secs=1))
    b = write_wav(tmp_path / "b.wav", tone([440.0], secs=1))
    c = write_wav(tmp_path / "c.wav", tone([220.0], secs=1))
    assert fingerprint(a) == fingerprint(a) == fingerprint(b)
    assert fingerprint(a) != fingerprint(c)


def test_untagged_file_without_dash_uses_stem(tmp_path, write_wav):
    p = write_wav(tmp_path / "Bruja.wav", tone([440.0], secs=1))
    info = read_file_info(p)
    assert (info.artist, info.title) == ("", "Bruja")
    assert info.tag_bpm is None and info.tag_key is None
