from bpmmonster.model.values import Candidate, Flag, Source
from bpmmonster.resolve.energy import resolve_energy
from bpmmonster.resolve.key import resolve_key


def k(value, source, conf):
    return Candidate("key", value, source, conf)


def e(value, source, conf):
    return Candidate("energy", str(value), source, conf)


def test_key_manual_wins():
    r = resolve_key([k("8A", Source.ANALYSIS, 0.7), k("Fm", Source.MANUAL, 1.0)])
    assert r.value == "4A"
    assert r.confidence == 1.0


def test_key_agreement_beats_single_confident_source():
    r = resolve_key([
        k("8A", Source.ANALYSIS, 0.6),
        k("Am", Source.FILE_TAG, 0.5),
        k("9A", Source.GETSONGBPM, 0.8),
    ])
    assert r.value == "8A"
    assert Flag.DISAGREEMENT in r.flags


def test_key_single_sources_pick_most_confident():
    r = resolve_key([k("8A", Source.ANALYSIS, 0.6), k("9A", Source.GETSONGBPM, 0.8)])
    assert r.value == "9A"
    assert Flag.DISAGREEMENT in r.flags


def test_key_all_agree_no_flags():
    r = resolve_key([k("8A", Source.ANALYSIS, 0.6), k("Am", Source.GETSONGBPM, 0.8)])
    assert r.value == "8A"
    assert r.flags == ()
    assert r.confidence == 1.0


def test_key_ignores_unparseable_and_empty():
    assert resolve_key([k("???", Source.FILE_TAG, 0.5)]).value is None
    assert resolve_key([]).value is None


def test_energy_manual_then_confidence():
    assert resolve_energy([e(6.0, Source.ANALYSIS, 0.6), e(8, Source.MANUAL, 1.0)]).value == "8.0"
    assert resolve_energy([e(6.0, Source.ANALYSIS, 0.6), e(7, Source.GETSONGBPM, 0.5)]).value == "6.0"
    assert resolve_energy([]).value is None
