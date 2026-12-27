# src/bpmmonster/ui/track_model.py
"""Table model: one row per track."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt

from bpmmonster.library import FLAG_LABELS, CHECK_FLAGS, TrackRow
from bpmmonster.model.values import Flag

from bpmmonster.harmony.scoring import ENERGY_ENABLED

# Heard key and time signature live in the song card; 3/4 tracks also get a pill in Check.
COLUMNS = tuple(c for c in ("", "Title", "Artist", "Album", "BPM", "Key", "Energy", "Tags", "Check")
                if ENERGY_ENABLED or c != "Energy")
MIX_COLUMNS = ("#",) + tuple(c for c in ("", "Title", "Artist", "BPM", "Key", "Energy", "Tags", "Check")
                             if ENERGY_ENABLED or c != "Energy")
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
    if r.time_signature != "4/4":
        pills.append((r.time_signature, "accent"))
    pills += [(CHECK_PILLS[f], "warn") for f in r.flags if f in CHECK_PILLS]
    if not pills and r.manual:
        pills.append(("manual", "ok"))
    return pills


def _transition_pills(t, time_sig: str = "3/4") -> list[tuple[str, str]]:
    """Score pill for the transition into a track, plus its warnings."""
    s = t.score
    if s.blocked:
        main = (time_sig, "danger")
    elif s.key_relation == "clash":
        main = (str(s.total), "danger")
    else:
        main = (str(s.total), "ok" if s.total >= 85 else "accent" if s.total >= 70 else "warn")
    short = {"different time signature: hard cut": None, "key clash": "clash",
             "detuned after stretching": "detuned"}
    pills = [main]
    for w in t.warnings:
        label = short.get(w, w.split(" (")[0] if w.startswith("big stretch") else w)
        if label:
            pills.append((label, "warn"))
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
        self._mix: dict | None = None   # track_id -> (position, locked, Transition | None)

    def columns(self) -> tuple[str, ...]:
        return MIX_COLUMNS if self._mix is not None else COLUMNS

    def set_mix_info(self, info: dict | None) -> None:
        """Mix overlay: position column, lock badge, heard key and score of the transition in."""
        self.beginResetModel()
        self._mix = info
        self.endResetModel()

    def set_rows(self, rows: list[TrackRow], mix: dict | None = None) -> None:
        """Rows and mix overlay together, so the table is rebuilt once."""
        self.beginResetModel()
        self._rows = list(rows)
        self._mix = mix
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
        return 0 if parent.isValid() else len(self.columns())

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.columns()[section]
        if orientation == Qt.Horizontal and role == Qt.TextAlignmentRole:
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        r = self._rows[index.row()]
        name = self.columns()[index.column()]
        mix = self._mix.get(r.id) if self._mix is not None else None
        trans = mix[2] if mix else None
        if role == ID_ROLE:
            return r.id
        if role == PILLS_ROLE:
            if name == "Check":
                return _transition_pills(trans, r.time_signature) + _check_pills(r) if trans else _check_pills(r)
            if name == "BPM" and r.bpm_mark:
                return [(r.bpm_mark, "warn")]
            if name == "Time" and r.time_signature != "4/4":
                return [(r.time_signature, "accent")]
            return None
        if role == PILL_TEXT_ROLE:
            return self.data(index, Qt.DisplayRole) if name == "BPM" else None
        if role == Qt.ToolTipRole and name == "Tags":
            return ", ".join(r.tags) or None
        if role == Qt.ToolTipRole and name == "Check" and trans is not None:
            return trans.score.breakdown()
        if role == Qt.ToolTipRole and name == "Check":
            return "\n".join(FLAG_LABELS.get(f, f) for f in r.flags) or None
        if role == SORT_ROLE:
            if name in ("BPM", "Energy"):
                v = r.bpm if name == "BPM" else r.energy
                return float(v) if v else -1.0
            if name == "#":
                return mix[0] if mix else 0
            return self.data(index, Qt.DisplayRole)
        if role != Qt.DisplayRole:
            return None
        if name == "#":
            return str(mix[0]) if mix else ""
        if name == "" and mix and mix[1]:
            return LOCK
        if name == "":
            return "🗎" if r.has_audio else "☁"
        if name == "Album":
            return r.album or ""
        if name == "Artist":
            return r.artist
        if name == "Title":
            return r.title
        if name == "BPM":
            return self._mark(_bpm_text(r.bpm), "bpm", r)
        if name == "Key":
            return self._mark(r.key, "key", r)
        if name == "Heard key" and trans is not None:
            return trans.heard_key or "–"
        if name == "Heard key":  # becomes the key after stretching once a mix sets the tempo
            return r.key or "–"
        if name == "Energy":
            return self._mark(f"{float(r.energy):.0f}" if r.energy else None, "energy", r)
        if name == "Time":  # 4/4 is the assumption, not a measurement: only show what differs
            return "" if r.time_signature == "4/4" else r.time_signature
        if name == "Tags":
            return ", ".join(r.tags)
        return _check_text(r)

    @staticmethod
    def _mark(text: str | None, field: str, r: TrackRow) -> str:
        if text is None:
            return "–"
        return f"{text} {LOCK}" if field in r.manual else text
