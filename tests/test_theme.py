

def test_pick_font_family_prefers_expressway_when_installed():
    from bpmmonster.ui.theme import pick_font_family
    assert pick_font_family(["Arial", "Expressway"]) == "Expressway"
    assert pick_font_family(["Arial", "Expressway Rg"]) == "Expressway Rg"
    assert pick_font_family(["Arial", "Segoe UI"]) is None
