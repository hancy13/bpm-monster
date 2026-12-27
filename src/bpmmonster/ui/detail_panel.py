# src/bpmmonster/ui/detail_panel.py
"""Cards under the track table: the selected track (candidates and one-click fixes)
and the best next tracks."""
from __future__ import annotations

import sqlite3

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from bpmmonster import library as lib
from bpmmonster.model.values import Source

FIELD_TITLES = {"bpm": "BPM", "key": "Key", "energy": "Energy"}


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear(item.layout())


def _muted(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    return lab


class DetailPanel(QFrame):
    """The selected-track card."""
    changed = Signal(int)

    def __init__(self, conn: sqlite3.Connection):
        super().__init__()
        self.setObjectName("card")
        self.conn = conn
        self.track_id: int | None = None
        self.field = "bpm"
        self.detail: lib.TrackDetail | None = None

        self.title_label = QLabel("Select a track")
        self.title_label.setObjectName("title")
        self.sub_label = _muted()
        self.sub_label.setWordWrap(True)

        self.field_group = QButtonGroup(self)
        self.field_group.setExclusive(True)
        tabs = QHBoxLayout()
        tabs.setSpacing(6)
        from bpmmonster.harmony.scoring import ENERGY_ENABLED
        for f in ("bpm", "key") + (("energy",) if ENERGY_ENABLED else ()):
            b = QPushButton(FIELD_TITLES[f])
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setChecked(f == "bpm")
            b.clicked.connect(lambda _=False, f=f: self.set_field(f))
            self.field_group.addButton(b)
            tabs.addWidget(b)
        tabs.addStretch(1)
        self.time_combo = QComboBox()
        self.time_combo.addItems(lib.TIME_SIGNATURES)
        self.time_combo.setToolTip("Time signature")
        self.time_combo.activated.connect(lambda _: self._act(
            lambda: lib.set_time_signature(self.conn, self.track_id, self.time_combo.currentText())))
        self.genre_edit = QLineEdit()
        self.genre_edit.setPlaceholderText("Genre")
        self.genre_edit.setMaximumWidth(140)
        self.genre_edit.editingFinished.connect(self._genre_edited)
        tabs.addWidget(self.time_combo)
        tabs.addWidget(self.genre_edit)

        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("Tags, comma separated (latin, peak time)")
        self.tags_edit.editingFinished.connect(self._tags_edited)
        self.hard_cut = QCheckBox("Allow hard cut")
        self.hard_cut.setToolTip("Let this track sit next to a different time signature (3/4 ↔ 4/4)")
        self.hard_cut.toggled.connect(self._hard_cut_toggled)
        extra = QHBoxLayout()
        extra.addWidget(self.tags_edit, 1)
        extra.addWidget(self.hard_cut)

        self.cand_title = QLabel("BPM candidates")
        self.cand_title.setObjectName("section")
        self.cand_grid = QGridLayout()
        self.cand_grid.setHorizontalSpacing(18)
        self.cand_grid.setVerticalSpacing(2)
        self.reason = QLabel("")
        self.reason.setObjectName("reason")
        self.reason.setWordWrap(True)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)
        layout.addWidget(self.title_label)
        layout.addWidget(self.sub_label)
        self.heard_label = _muted()
        self.heard_label.setToolTip("After the track is sped up or slowed down to the mix tempo")
        self.heard_label.hide()
        layout.addWidget(self.heard_label)
        layout.addLayout(tabs)
        layout.addLayout(extra)
        layout.addWidget(self.cand_title)
        layout.addLayout(self.cand_grid)
        layout.addWidget(self.reason)
        layout.addLayout(self.buttons)
        layout.addStretch(1)
        self.show_track(None)

    # --- showing ------------------------------------------------------------
    def set_field(self, field: str) -> None:
        self.field = field
        for b in self.field_group.buttons():
            b.setChecked(b.text() == FIELD_TITLES[field])
        self._render()

    def set_heard_key(self, text: str | None) -> None:
        """Shown only inside a mix: the key you actually hear at the mix tempo."""
        self.heard_label.setText(f"Heard key in this mix: {text}" if text else "")
        self.heard_label.setVisible(bool(text))

    def show_track(self, track_id: int | None) -> None:
        self.track_id = track_id
        self.detail = lib.track_detail(self.conn, track_id) if track_id is not None else None
        self._render()

    def _render(self) -> None:
        _clear(self.cand_grid)
        _clear(self.buttons)
        d = self.detail
        for w in (self.cand_title, self.reason, self.time_combo, self.genre_edit,
                  self.tags_edit, self.hard_cut):
            w.setVisible(d is not None)
        for b in self.field_group.buttons():
            b.setVisible(d is not None)
        if d is None:
            self.title_label.setText("Select a track")
            self.sub_label.setText("Pick a track to see where its BPM and key came from.")
            return
        r = d.row
        self.title_label.setText(r.title or "(untitled)")
        bits = [r.artist or "Unknown artist"]
        if r.genre:
            bits.append(r.genre.lower())
        bits.append("has audio" if r.has_audio else "metadata only")
        if r.status != "ok":
            bits.append(f"{r.status} ({(d.status_reason or '').split(':')[0][:50]})")
        self.sub_label.setText(" · ".join(bits))
        self.sub_label.setToolTip(d.path or "")
        self.time_combo.setCurrentText(r.time_signature)
        self.genre_edit.setText(r.genre or "")
        self.tags_edit.setText(", ".join(r.tags))
        self.hard_cut.blockSignals(True)
        self.hard_cut.setChecked(r.allow_hard_cut)
        self.hard_cut.blockSignals(False)

        fd = d.fields[self.field]
        self.cand_title.setText(f"{FIELD_TITLES[self.field]} candidates")
        if not fd.candidates:
            self.cand_grid.addWidget(_muted("No values yet"), 0, 0)
        for i, c in enumerate(fd.candidates):
            name = QLabel(lib.SOURCE_LABELS.get(c.source, c.source))
            value = QLabel(lib._fmt(c.value) if self.field != "key" else c.value)
            conf = _muted(f"{c.confidence:.2f}")
            self.cand_grid.addWidget(name, i, 0)
            self.cand_grid.addWidget(value, i, 1)
            self.cand_grid.addWidget(conf, i, 2)
        self.cand_grid.setColumnStretch(0, 3)
        self.cand_grid.setColumnStretch(1, 1)
        self.cand_grid.setColumnStretch(2, 1)

        text = lib.explain(d, self.field)
        self.reason.setText(text or "")
        self.reason.setVisible(bool(text))

        shown = self._shown(fd.resolved)
        is_manual = self.field in r.manual
        if fd.resolved is not None:
            confirm = QPushButton(f"🔒 Yours: {shown}" if is_manual else f"✓  Confirm {shown}")
            confirm.setEnabled(not is_manual)
            confirm.clicked.connect(lambda: self.confirm(self.field))
            self.buttons.addWidget(confirm)
        others = []
        for c in fd.candidates:
            if c.source == Source.MANUAL or self._same(c.value, fd.resolved):
                continue
            if any(self._same(c.value, o.value) for o in others):
                continue
            others.append(c)
        for c in others[:2]:
            b = QPushButton(f"Use {self._shown(c.value)}")
            b.setToolTip(f"From {lib.SOURCE_LABELS.get(c.source, c.source)}")
            b.clicked.connect(lambda _=False, src=c.source: self.use(self.field, src))
            self.buttons.addWidget(b)
        edit = QPushButton("✎")
        edit.setToolTip(f"Type a {FIELD_TITLES[self.field]} yourself")
        edit.setFixedWidth(40)
        edit.clicked.connect(lambda: self.edit(self.field))
        self.buttons.addWidget(edit)
        if is_manual:
            undo = QPushButton("Undo mine")
            undo.setToolTip("Go back to the automatic value")
            undo.clicked.connect(lambda: self.clear(self.field))
            self.buttons.addWidget(undo)
        self.buttons.addStretch(1)

    def _shown(self, v: str | None) -> str:
        if v is None:
            return "–"
        return v if self.field == "key" else lib._fmt(v)

    def _same(self, a: str | None, b: str | None) -> bool:
        if a is None or b is None:
            return False
        if self.field == "key":
            return a.upper() == b.upper()
        return abs(float(a) - float(b)) < 0.05

    # --- actions --------------------------------------------------------------
    def _act(self, action) -> None:
        if self.track_id is None:
            return
        try:
            action()
        except ValueError as exc:
            QMessageBox.warning(self, "BPM Monster", str(exc))
            return
        tid = self.track_id
        self.show_track(tid)
        self.changed.emit(tid)

    def confirm(self, field: str) -> None:
        self._act(lambda: lib.confirm_value(self.conn, self.track_id, field))

    def use(self, field: str, source: str) -> None:
        self._act(lambda: lib.use_candidate(self.conn, self.track_id, field, source))

    def edit(self, field: str) -> None:
        current = self.detail.fields[field].resolved or "" if self.detail else ""
        text, ok = QInputDialog.getText(self, "BPM Monster", f"New {FIELD_TITLES[field]}:", text=current)
        if ok and text.strip():
            self._act(lambda: lib.set_manual(self.conn, self.track_id, field, text.strip()))

    def clear(self, field: str) -> None:
        self._act(lambda: lib.clear_manual(self.conn, self.track_id, field))

    def _genre_edited(self) -> None:
        if self.track_id is None or self.detail is None:
            return
        if self.genre_edit.text().strip() != (self.detail.row.genre or ""):
            self._act(lambda: lib.set_genre(self.conn, self.track_id, self.genre_edit.text()))

    def _tags_edited(self) -> None:
        if self.track_id is None or self.detail is None:
            return
        if self.tags_edit.text() != ", ".join(self.detail.row.tags):
            self._act(lambda: lib.set_tags(self.conn, self.track_id, self.tags_edit.text()))

    def _hard_cut_toggled(self, on: bool) -> None:
        self._act(lambda: lib.set_allow_hard_cut(self.conn, self.track_id, on))


class _Elided:
    """Shortens its text with … to fit, so one long name can't push the other columns out."""
    def _init_text(self, text: str) -> None:
        self.full_text = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(40)

    def set_full_text(self, text: str) -> None:
        self.full_text = text
        self._elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self.full_text, Qt.ElideRight, self.width()))


class ElidedLink(_Elided, QPushButton):
    def __init__(self, text: str):
        super().__init__(text)
        self.setObjectName("link")
        self._init_text(text)


class ElidedLabel(_Elided, QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setTextFormat(Qt.PlainText)
        self._init_text(text)


NEXT_SHOWN = 200


class _NextRow:
    """One line of the list. Lines are reused for the next song: making new ones on every click lags."""
    def __init__(self, card: "NextTracksCard", i: int):
        self.track_id: int | None = None
        self.name = ElidedLink("")
        self.name.setCursor(Qt.PointingHandCursor)
        self.name.clicked.connect(lambda: card.picked.emit(self.track_id))
        self.artist = ElidedLabel("")
        self.bpm, self.key, self.heard, self.pill = QLabel(), QLabel(), QLabel(), QLabel()
        self.pill.setAlignment(Qt.AlignCenter)
        self.plus = QPushButton("+")
        self.plus.setObjectName("addBtn")
        self.plus.setFixedSize(26, 26)
        self.plus.setCursor(Qt.PointingHandCursor)
        self.plus.clicked.connect(lambda: card.add_after.emit(self.track_id))
        for col, w in enumerate((self.name, self.artist, self.bpm, self.key, self.heard)):
            card.grid.addWidget(w, i, col)
        card.grid.addWidget(self.pill, i, 5, Qt.AlignLeft | Qt.AlignVCenter)
        card.grid.addWidget(self.plus, i, 6)

    def set_visible(self, on: bool) -> None:
        for w in (self.name, self.artist, self.bpm, self.key, self.heard, self.pill, self.plus):
            w.setVisible(on)

    def show(self, n: "lib.NextTrack", target: str | None, in_list: set[int]) -> None:
        row, sc = n.row, n.score
        self.track_id = row.id
        self.name.set_full_text(row.title)
        self.name.setToolTip(f"{row.artist} – {row.title}")
        self.artist.set_full_text(row.artist or "–")
        self.artist.setToolTip(row.artist or "")
        self.bpm.setText(lib._fmt(row.bpm))
        self.key.setText(row.key or "–")
        self.heard.setText((sc.heard_key + ("≈" if sc.detuned else "")) if sc.heard_key else "–")
        if sc.blocked:
            kind = "warn"
        elif sc.key_relation == "clash":
            kind = "danger"
        else:
            kind = "ok" if sc.total >= 85 else "accent" if sc.total >= 70 else "warn"
        self.pill.setText(row.time_signature if sc.blocked else str(sc.total))
        self.pill.setToolTip(sc.breakdown())
        if self.pill.objectName() != f"pill_{kind}":
            self.pill.setObjectName(f"pill_{kind}")
            self.pill.style().unpolish(self.pill)  # pick up the new colour
            self.pill.style().polish(self.pill)
        self.plus.setText("✓" if row.id in in_list else "+")  # ✓ = already in the list
        self.plus.setEnabled(bool(target))
        if not target:
            self.plus.setToolTip("Open a playlist or mix to add tracks to it")
        elif row.id in in_list:
            self.plus.setToolTip(f"Already in {target}. Click to move it right after the selected track")
        else:
            self.plus.setToolTip(f"Add to {target}, right after the selected track")


class NextTracksCard(QFrame):
    """Best next tracks for the selected one. Click a row to jump to it; + puts it after the
    selected track in the open playlist or mix."""
    picked = Signal(int)
    add_after = Signal(int)

    def __init__(self, conn: sqlite3.Connection):
        super().__init__()
        self.setObjectName("card")
        self.conn = conn
        self.current_view_ids = lambda: None  # set by the window: ids in the list being viewed
        self.target_list_name = lambda: None  # set by the window: open playlist/mix name, if any
        self.track_id: int | None = None
        title = QLabel("Best next tracks")
        title.setObjectName("title")
        self.source = QComboBox()
        self.source.setToolTip("Where suggestions come from")
        # long playlist names must not widen this card and squeeze the selected-track one
        self.source.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.source.setMinimumContentsLength(14)
        self.source.currentIndexChanged.connect(lambda _i: self.show_track(self.track_id))
        self.same_style = QCheckBox("Same genre / tags")
        self.same_style.setToolTip("Only tracks that share this track's genre or one of its tags")
        self.same_style.toggled.connect(lambda _on: self.show_track(self.track_id))
        self.sort = QComboBox()
        self.sort.addItem("Best match", "score")
        self.sort.addItem("Closest BPM + key", "bpm_key")
        self.sort.addItem("Closest BPM", "bpm")
        self.sort.addItem("Closest key", "key")
        self.sort.setToolTip("Best match: key, BPM and tags together\n"
                             "Closest BPM + key: nearest tempo first, with clashing keys moved down\n"
                             "Closest BPM: nearest tempo first, whatever the key\n"
                             "Closest key: same key first, then keys that fit, clashes last\n"
                             "Half and double speed count as close")
        self.sort.currentIndexChanged.connect(lambda _i: self.show_track(self.track_id))
        head = QHBoxLayout()
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(_muted("From"))
        head.addWidget(self.source, 1)
        head.addWidget(_muted("Sort"))
        head.addWidget(self.sort)
        head.addWidget(self.same_style)
        self.reload_sources()
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(3)
        self.heads = [_muted(h) for h in ("Track", "Artist", "BPM", "Key", "Heard", "Score", "")]
        for j, h in enumerate(self.heads):
            self.grid.addWidget(h, 0, j)
        self.grid.setColumnStretch(0, 3)
        self.grid.setColumnStretch(1, 2)
        self.rows: list[_NextRow] = []
        self.note = _muted("Hover a score for its breakdown: key, BPM, tags")
        self.note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)
        layout.addLayout(head)
        from PySide6.QtWidgets import QScrollArea, QWidget
        inner = QWidget()
        inner_l = QVBoxLayout(inner)
        inner_l.setContentsMargins(0, 0, 6, 0)
        inner_l.addLayout(self.grid)
        inner_l.addStretch(1)
        scroll = self.scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        layout.addWidget(scroll, 1)
        layout.addWidget(self.note)
        self.show_track(None)

    def reload_sources(self) -> None:
        """Whole library, the list being viewed, and every playlist/mix/folder/import."""
        from bpmmonster.store import lists as LS
        keep = self.source.currentData()
        self.source.blockSignals(True)
        self.source.clear()
        self.source.addItem("Whole library", "all")
        self.source.addItem("List I'm viewing", "view")
        for l in LS.all_lists(self.conn):
            if l.kind != "folder":
                self.source.addItem(f"{l.kind.capitalize()}: {l.name}", f"list:{l.id}")
        for s in LS.all_sources(self.conn):
            label = "Folder" if s.kind == "folder" else s.kind.capitalize()
            self.source.addItem(f"{label}: {s.name}", f"source:{s.id}")
        i = self.source.findData(keep) if keep else 0
        self.source.setCurrentIndex(max(i, 0))
        self.source.blockSignals(False)

    def _pool(self) -> set[int] | None:
        choice = self.source.currentData() or "all"
        if choice == "all":
            return None
        if choice == "view":
            ids = self.current_view_ids()
            return set(ids) if ids is not None else None
        from bpmmonster.store import lists as LS
        kind, _, ident = choice.partition(":")
        ids = LS.list_track_ids(self.conn, int(ident)) if kind == "list" else LS.source_track_ids(self.conn, int(ident))
        return set(ids)

    def show_track(self, track_id: int | None) -> None:
        self.track_id = track_id
        if track_id is None:
            self._fill([], "Select a track to see what mixes well after it.")
            return
        nxt = lib.best_next(self.conn, track_id, limit=NEXT_SHOWN, pool=self._pool(),
                            same_style=self.same_style.isChecked(), sort=self.sort.currentData())
        note = "Hover a score for its breakdown: key, BPM, tags"
        if not nxt:
            note = "Nothing within 10% BPM of this track here. Try another source."
            if self.same_style.isChecked():
                d = lib.track_detail(self.conn, track_id)
                if d and not lib.style_words(d.row):
                    note = "Give this track a genre or tags first (in the card on the left)."
        self._fill(nxt, note)

    def _fill(self, nxt: list, note: str) -> None:
        inner = self.scroll.widget()
        inner.setUpdatesEnabled(False)
        inner.hide()  # else every line shown or hidden lays out the whole list again
        try:
            self.scroll.verticalScrollBar().setValue(0)
            self.note.setText(note)
            target = self.target_list_name() if nxt else None
            in_list = set(self.current_view_ids() or []) if target else set()
            while len(self.rows) < len(nxt):
                self.rows.append(_NextRow(self, len(self.rows) + 1))
            for h in self.heads:
                h.setVisible(bool(nxt))
            for i, line in enumerate(self.rows):
                if i < len(nxt):
                    line.show(nxt[i], target, in_list)
                line.set_visible(i < len(nxt))
        finally:
            inner.show()
            inner.setUpdatesEnabled(True)
