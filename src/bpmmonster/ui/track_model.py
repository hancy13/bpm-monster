# src/bpmmonster/ui/track_model.py
"""Table model: one row per track."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from bpmmonster.library import FLAG_LABELS, CHECK_FLAGS, TrackRow
from bpmmonster.model.values import Flag

COLUMNS = ("", "Title", "Artist", "BPM", "Key", "Heard key", "Energy", "Time", "Tags", "Check")
LOCK = "🔒"
ID_ROLE = Qt.UserRole + 1
SORT_ROLE = Qt.UserRole + 2
PILLS_ROLE = Qt.UserRole + 3       # list of (label, kind) drawn by theme.PillDelegate
PILL_TEXT_ROLE = Qt.UserRole + 4   # text drawn before the pills (None = pills only)
CHECK_PILLS = {
    Flag.HALF_DOUBLE: "confirm",
    Flag.DISAGREEMENT: "sources disagree",
    Flag.TRIPLET: "2:3 relation",
    Flag.OUTSIDE_GENRE: "genre range?",
}


def _check_pills(r: TrackRow) -> list[tuple[str, str]]:
    pills = [] if r.status == "ok" else [(r.status, "danger")]
    pills += [(CHECK_PILLS[f], "warn") for f in r.flags if f in CHECK_PILLS]
    if not pills and r.manual:
        pills.append(("manual", "ok"))
    return pills


def _bpm_text(v: str | None) -> str | None:
    if not v:
        return None
    f = float(v)
    return f"{f:.0f}" if abs(f - round(f)) < 0.05 else f"{f:.1f}"


def _check_text(r: TrackRow) -> str:
    parts = [] if r.status == "ok" else [r.status]
    parts += [FLAG_LABELS.get(f, f) for f in r.flags if f in CHECK_FLAGS]
    return ", ".join(parts)


class TrackTableModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self._rows: list[TrackRow] = []

    def set_rows(self, rows: list[TrackRow]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def row_at(self, i: int) -> TrackRow:
        return self._rows[i]

    def row_of_id(self, track_id: int) -> int | None:
        return next((i for i, r in enumerate(self._rows) if r.id == track_id), None)

    def flags(self, index):
        f = super().flags(index)
        return f | Qt.ItemIsDragEnabled if index.isValid() else f

    def mimeTypes(self):
        from bpmmonster.ui.sidebar import TRACKS_MIME
        return [TRACKS_MIME]

    def mimeData(self, indexes):
        from bpmmonster.ui.sidebar import tracks_mime
        ids = list(dict.fromkeys(self._rows[i.row()].id for i in indexes if i.isValid()))
        return tracks_mime(ids)

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return COLUMNS[section]
        if orientation == Qt.Horizontal and role == Qt.TextAlignmentRole:
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self._rows[index.row()]
        name = COLUMNS[index.column()]
        if role == ID_ROLE:
            return r.id
        if role == PILLS_ROLE:
            if name == "Check":
                return _check_pills(r)
            if name == "BPM" and r.bpm_mark:
                return [(r.bpm_mark, "warn")]
            if name == "Time" and r.time_signature != "4/4":
                return [(r.time_signature, "accent")]
            return None
        if role == PILL_TEXT_ROLE:
            return self.data(index, Qt.DisplayRole) if name == "BPM" else None
        if role == Qt.ToolTipRole and name == "Tags":
            return ", ".join(r.tags) or None
        if role == Qt.ToolTipRole and name == "Check":
            return "\n".join(FLAG_LABELS.get(f, f) for f in r.flags) or None
        if role == SORT_ROLE:
            if name in ("BPM", "Energy"):
                v = r.bpm if name == "BPM" else r.energy
                return float(v) if v else -1.0
            return self.data(index, Qt.DisplayRole)
        if role != Qt.DisplayRole:
            return None
        if name == "":
            return "🗎" if r.has_audio else "☁"
        if name == "Artist":
            return r.artist
        if name == "Title":
            return r.title
        if name == "BPM":
            return self._mark(_bpm_text(r.bpm), "bpm", r)
        if name == "Key":
            return self._mark(r.key, "key", r)
        if name == "Heard key":  # becomes the key after stretching once a mix sets the tempo
            return r.key or "–"
        if name == "Energy":
            return self._mark(f"{float(r.energy):.0f}" if r.energy else None, "energy", r)
        if name == "Time":
            return r.time_signature
        if name == "Tags":
            return ", ".join(r.tags)
        return _check_text(r)

    @staticmethod
    def _mark(text: str | None, field: str, r: TrackRow) -> str:
        if text is None:
            return "–"
        return f"{text} {LOCK}" if field in r.manual else text
