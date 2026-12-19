

def test_pick_font_family_prefers_expressway_when_installed():
    from bpmmonster.ui.theme import pick_font_family
    assert pick_font_family(["Arial", "Expressway"]) == "Expressway"
    assert pick_font_family(["Arial", "Expressway Rg"]) == "Expressway Rg"
    assert pick_font_family(["Arial", "Segoe UI"]) is None


def test_scale_font_sizes():
    from bpmmonster.ui.theme import scale_font_sizes
    assert scale_font_sizes("a { font-size: 13px; } b { font-size:20px }", 1) == "a { font-size: 14px; } b { font-size: 21px }"
