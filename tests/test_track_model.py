from PySide6.QtCore import Qt

from bpmmonster.library import TrackRow
from bpmmonster.ui.track_model import COLUMNS, ID_ROLE, PILLS_ROLE, SORT_ROLE, TrackTableModel


def row(**kw):
    base = dict(id=1, artist="Madonna", title="Hung Up", has_audio=True, bpm="123.00", key="10A",
                energy="7.0", time_signature="4/4", genre=None, status="ok", flags=(), manual=frozenset())
    base.update(kw)
    return TrackRow(**base)


def test_display_and_roles(qtbot):
    m = TrackTableModel()
    m.set_rows([row(), row(id=2, title="Bruja", has_audio=False, bpm=None, time_signature="3/4",
                        flags=("disagreement",), manual=frozenset({"key"}))])
    assert m.rowCount() == 2 and m.columnCount() == len(COLUMNS)
    col = {name: i for i, name in enumerate(COLUMNS)}
    assert m.data(m.index(0, col["BPM"])) == "123.0"
    assert m.data(m.index(0, col[""])) == "♪"
    assert m.data(m.index(1, col[""])) == "☁"
    assert m.data(m.index(1, col["BPM"])) == "–"
    assert m.data(m.index(1, col["Key"])) == "10A ✓"
    assert m.data(m.index(1, col["Check"])) == "sources disagree"
    assert m.data(m.index(1, col["Time"])) == "3/4"
    assert m.data(m.index(1, 0), ID_ROLE) == 2
    assert m.data(m.index(0, col["BPM"]), SORT_ROLE) == 123.0
    assert m.data(m.index(1, col["Check"]), PILLS_ROLE) == [("sources disagree", "warn")]
    assert m.data(m.index(0, col["Check"]), PILLS_ROLE) == []
    assert m.data(m.index(1, col["Time"]), PILLS_ROLE) == [("3/4", "accent")]
    assert m.data(m.index(0, col["Time"]), PILLS_ROLE) is None
    assert m.headerData(col["BPM"], Qt.Horizontal) == "BPM"


def test_row_of_id(qtbot):
    m = TrackTableModel()
    m.set_rows([row(id=5), row(id=9)])
    assert m.row_of_id(9) == 1
    assert m.row_of_id(42) is None
