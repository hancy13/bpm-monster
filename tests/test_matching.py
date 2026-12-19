import pytest

from bpmmonster.lookup.matching import STRONG, WEAK, match_score, normalize_artist, normalize_title


@pytest.mark.parametrize("raw,expected", [
    ("I Want Your Soul (Original)", "i want your soul"),
    ("01 - Erotica", "erotica"),
    ("03. Sauna (Extended Version)", "sauna"),
    ("Memória", "memoria"),
    ("Magic Wand feat. Barry Can't Swim", "magic wand"),
    ("Finally [12″ Choice Mix]", "finally"),
    ("Is This Love?", "is this love"),
])
def test_normalize_title(raw, expected):
    assert normalize_title(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("ROSALÍA & Carminho", "rosalia"),
    ("The Avalanches feat. Cola Boyy & Mick Jones", "the avalanches"),
    ("Panda Bear, Sonic Boom", "panda bear"),
    ("", ""),
])
def test_normalize_artist(raw, expected):
    assert normalize_artist(raw) == expected


def test_strong_matches():
    assert match_score("Hung Up", "Madonna", "Hung Up", "Madonna") == pytest.approx(1.0)
    assert match_score("Porcelana", "ROSALÍA", "Porcelana", "Rosalía") >= STRONG
    assert match_score("01 - Erotica", "Madonna", "Erotica", "Madonna") >= STRONG
    assert match_score("Magic Wand", "The Avalanches feat. Barry Can’t Swim", "Magic Wand", "The Avalanches") >= STRONG


def test_remix_is_only_a_suggestion():
    s = match_score("Hung Up", "Madonna", "Hung Up (Tracy Young Remix)", "Madonna")
    assert WEAK <= s < STRONG


def test_different_song_is_rejected():
    assert match_score("Hung Up", "Madonna", "Frozen", "Madonna") < WEAK


def test_missing_artist_never_auto_applies():
    assert match_score("Bruja", "", "Bruja", "Someone") < STRONG


def test_same_artist_different_title_is_not_a_suggestion():
    assert match_score("Rope", "Swans", "Your Property", "Swans") < WEAK


def test_remaster_and_radio_edit_tails_match_but_remix_does_not_auto_apply():
    from bpmmonster.lookup.matching import STRONG
    assert match_score("Hung Up - 2011 Remaster", "Madonna", "Hung Up", "Madonna") >= STRONG
    assert match_score("Hung Up - Radio Edit", "Madonna", "Hung Up", "Madonna") >= STRONG
    assert match_score("Make You Scream - Kamixlo Remix", "VTSS", "Make You Scream", "VTSS") < STRONG


def test_same_title_by_another_artist_is_not_even_a_suggestion():
    assert match_score("COLMILLO", "Tainy, J Balvin", "Colmillo", "Omar Rodriguez") < WEAK
    assert match_score("Halo", "Beyoncé", "Halo", "Beyonce") >= 0.85
