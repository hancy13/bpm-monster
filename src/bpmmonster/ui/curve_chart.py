# src/bpmmonster/ui/curve_chart.py
"""BPM curve: target (dashed) vs actual, plus the mix card around it."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton, QVBoxLayout, QWidget

from bpmmonster.ui import theme


class CurveChart(QWidget):
    def __init__(self):
        super().__init__()
        self.target: list[float] = []
        self.actual: list[float] = []
        self.setMinimumHeight(120)

    def set_data(self, target: list[float], actual: list[float]) -> None:
        self.target, self.actual = target, actual
        self.update()

    def paintEvent(self, _):
        p = theme.current()
        qp = QPainter(self)
        qp.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(34, 8, -8, -18)
        vals = [v for v in self.target + self.actual if v]
        if len(self.actual) < 2 or not vals:
            qp.setPen(QColor(p.muted))
            qp.drawText(self.rect(), Qt.AlignCenter, "Build the mix to see its BPM curve")
            return
        lo, hi = min(vals) - 3, max(vals) + 3
        n = max(len(self.target), len(self.actual))

        def pt(i, v):
            x = r.left() + (r.width() * i / (n - 1) if n > 1 else 0)
            return QPointF(x, r.bottom() - (v - lo) / (hi - lo) * r.height())

        qp.setPen(QColor(p.muted))
        for v in (lo + 3, hi - 3):
            y = pt(0, v).y()
            qp.drawText(QRectF(0, y - 8, 30, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v:.0f}")
        if self.target:
            pen = QPen(QColor(p.muted), 1.5, Qt.DashLine)
            qp.setPen(pen)
            for i in range(len(self.target) - 1):
                qp.drawLine(pt(i, self.target[i]), pt(i + 1, self.target[i + 1]))
        accent = QColor(p.accent)
        qp.setPen(QPen(accent, 2))
        pts = [pt(i, v) for i, v in enumerate(self.actual)]
        for a, b in zip(pts, pts[1:]):
            qp.drawLine(a, b)
        qp.setBrush(accent)
        for q in pts:
            qp.drawEllipse(q, 2.5, 2.5)
        qp.setPen(QColor(p.muted))
        qp.drawText(QRectF(r.left(), r.bottom() + 2, r.width(), 16), Qt.AlignLeft, "1")
        qp.drawText(QRectF(r.left(), r.bottom() + 2, r.width(), 16), Qt.AlignRight, str(n))


class MixCard(QFrame):
    regenerate = Signal()
    export = Signal(str)   # "txt" | "csv" | "m3u"

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        title = QLabel("BPM curve")
        title.setObjectName("title")
        self.chart = CurveChart()
        self.notes = QLabel("")
        self.notes.setObjectName("muted")
        self.notes.setWordWrap(True)
        regen = QPushButton("↻  Regenerate unlocked")
        regen.clicked.connect(self.regenerate)
        exp = QToolButton()
        exp.setText("Export…")
        exp.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(exp)
        m.addAction("Set list (TXT)", lambda: self.export.emit("txt"))
        m.addAction("Set list (CSV)", lambda: self.export.emit("csv"))
        m.addAction("Playlist (M3U)", lambda: self.export.emit("m3u"))
        exp.setMenu(m)
        exp.setObjectName("more")
        btns = QHBoxLayout()
        btns.addWidget(regen)
        btns.addWidget(exp)
        btns.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.addWidget(title)
        lay.addWidget(self.chart, 1)
        lay.addWidget(self.notes)
        lay.addLayout(btns)
