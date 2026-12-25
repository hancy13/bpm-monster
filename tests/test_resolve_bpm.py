from bpmmonster.model.values import Candidate, Flag, Source
from bpmmonster.resolve.bpm import resolve_bpm


def c(value, source, conf):
    return Candidate("bpm", str(value), source, conf)


def test_manual_always_wins():
    r = resolve_bpm([c(184.1, Source.ANALYSIS, 0.62), c(90, Source.MANUAL, 1.0)], (88, 100))
    assert r.value == "90.00"
    assert r.confidence == 1.0
    assert r.flags == ()


def test_single_analysis_halved_by_genre():
    r = resolve_bpm([c(184.1, Source.ANALYSIS, 0.62)], (88, 100))
    assert r.value == "92.05"
    assert Flag.HALF_DOUBLE in r.flags
    assert r.confidence == 0.62


def test_online_agreement_halves_analysis_without_genre():
    r = resolve_bpm([c(184.1, Source.ANALYSIS, 0.62), c(92, Source.GETSONGBPM, 0.8)], None)
    assert r.value == "92.00"
    assert Flag.HALF_DOUBLE in r.flags
    assert Flag.DISAGREEMENT not in r.flags
    assert r.confidence == 1.0


def test_real_disagreement_is_flagged():
    r = resolve_bpm([c(128, Source.ANALYSIS, 0.6), c(120, Source.GETSONGBPM, 0.8)], None)
    assert r.value == "120.00"
    assert Flag.DISAGREEMENT in r.flags


def test_likely_zone_keeps_140_instead_of_70():
    r = resolve_bpm([c(140, Source.ANALYSIS, 0.62)], None)
    assert r.value == "140.00"
    assert Flag.HALF_DOUBLE not in r.flags


def test_genre_doubles_for_drum_and_bass():
    r = resolve_bpm([c(87, Source.ANALYSIS, 0.62)], (160, 180))
    assert r.value == "174.00"
    assert Flag.HALF_DOUBLE in r.flags


def test_agreeing_sources_beat_genre_but_flag_it():
    r = resolve_bpm([c(184, Source.ANALYSIS, 0.62), c(184, Source.GETSONGBPM, 0.8)], (88, 100))
    assert r.value == "184.00"
    assert Flag.OUTSIDE_GENRE in r.flags


def test_no_candidates():
    r = resolve_bpm([], None)
    assert r.value is None
    assert Flag.LOW_CONFIDENCE in r.flags


def test_ignores_other_fields():
    r = resolve_bpm([Candidate("key", "8A", Source.ANALYSIS, 0.7), c(124, Source.ANALYSIS, 0.6)], None)
    assert r.value == "124.00"


# Regressions found on real music (2026-12-19 scan): one genre match must not
# override a confident normal-tempo reading.
def test_confident_normal_tempo_survives_hardcore_range():
    r = resolve_bpm([c(92.62, Source.ANALYSIS, 0.7)], (160, 200))  # Hum, tagged Post-Hardcore
    assert r.value == "92.62"
    assert Flag.HALF_DOUBLE not in r.flags


def test_confident_normal_tempo_survives_low_genre_range():
    r = resolve_bpm([c(122.95, Source.ANALYSIS, 0.7)], (60, 100))  # Janet Jackson, R&B
    assert r.value == "122.95"
    assert Flag.HALF_DOUBLE not in r.flags


# Found on real music: small analysis drift and 2:3 triplet errors.
def test_agreeing_sources_take_the_more_confident_value():
    r = resolve_bpm([c(136.76, Source.ANALYSIS, 0.7), c(139, Source.GETSONGBPM, 0.8)], None)  # Waschesalon
    assert r.value == "139.00"
    assert Flag.DISAGREEMENT not in r.flags
    assert r.confidence == 1.0


def test_triplet_error_fixed_when_online_supports_it():
    r = resolve_bpm([c(88.64, Source.ANALYSIS, 0.7), c(132, Source.GETSONGBPM, 0.8)], None)  # Porcelana
    assert r.value == "132.00"
    assert Flag.TRIPLET in r.flags
    assert Flag.DISAGREEMENT not in r.flags


def test_triplet_never_applied_from_one_source():
    r = resolve_bpm([c(88.64, Source.ANALYSIS, 0.7)], None)
    assert r.value == "88.64"
    assert Flag.TRIPLET not in r.flags


def test_impossible_bpm_is_ignored_unless_typed_in():
    assert resolve_bpm([c(486, Source.GETSONGBPM, 0.8)], None).value is None
    assert resolve_bpm([c(486, Source.GETSONGBPM, 0.8), c(121, Source.ANALYSIS, 0.6)], None).value == "121.00"
    assert resolve_bpm([c(230, Source.MANUAL, 1.0)], None).value == "230.00"
