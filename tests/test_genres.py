from bpmmonster.resolve.genres import DEFAULT_GENRES, match_genre


def test_simple_match():
    g = match_genre("Reggaeton", None)
    assert (g.name, g.lo, g.hi) == ("reggaeton", 88, 100)


def test_longest_alias_wins():
    assert match_genre("Tech House", None).name == "tech house"
    assert match_genre("Baile Funk", None).name == "baile funk"
    assert match_genre("Funk", None).name == "funk"


def test_aliases_and_punctuation():
    assert match_genre("Latin/Dembow", None).name == "reggaeton"
    assert match_genre("Drum & Bass", None).name == "drum and bass"
    assert match_genre("DnB", None).name == "drum and bass"
    assert match_genre("R&B", None).name == "r and b"


def test_falls_back_to_folder_path():
    g = match_genre(None, r"D:\Music\Dembow Classics\track.mp3")
    assert g.name == "reggaeton"
    assert match_genre("", "/Users/me/Music/Techno/x.wav").name == "techno"


def test_genre_text_beats_folder():
    assert match_genre("House", "/Music/Techno/x.wav").name == "house"


def test_unknown_returns_none():
    assert match_genre("Gregorian chant", "/music/misc/x.mp3") is None
    assert match_genre(None, None) is None


def test_table_is_sane():
    assert len(DEFAULT_GENRES) >= 40
    for g in DEFAULT_GENRES:
        assert 40 <= g.lo < g.hi <= 230, g.name


def test_post_hardcore_is_not_hardcore():
    assert match_genre("Post-Hardcore", None).name == "post hardcore"
    assert match_genre("Hardcore", None).name == "hardcore"


def test_contemporary_rnb_allows_uptempo():
    g = match_genre("Contemporary R&B", None)
    assert g.name == "r and b" and g.hi >= 123
