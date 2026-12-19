import csv

from bpmmonster.export import SetRow, m3u, set_list_csv, set_list_txt


ROWS = [SetRow(1, "One", "A", "120", "8A", "8A", None, "", "C:/m/one.mp3"),
        SetRow(2, "Two", "B", "126", "8A", "1A", -4.8, "score 62 · key clash", None)]


def test_txt_and_csv(tmp_path):
    txt = set_list_txt("Friday", ROWS)
    assert "Friday" in txt and "2. B – Two" in txt and "-4.8%" in txt
    p = tmp_path / "s.csv"
    set_list_csv(p, ROWS)
    rows = list(csv.reader(p.open(encoding="utf-8-sig")))
    assert rows[0][:4] == ["Position", "Title", "Artist", "BPM"]
    assert rows[2][6] == "-4.8"


def test_m3u():
    text = m3u(ROWS)
    assert text.startswith("#EXTM3U")
    assert "C:/m/one.mp3" in text
    assert "# ☁ B – Two (no file)" in text
