"""Draws the BPM Monster app icon (a one-eyed DJ monster) and writes PNG, ICO and ICNS.

Run:  python tools/make_icon.py   (outputs to src/bpmmonster/ui/assets/)
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
                           QPen, QRadialGradient)

OUT = Path(__file__).resolve().parents[1] / "src" / "bpmmonster" / "ui" / "assets"
S = 1024.0


def _wobbly_blob(cx: float, cy: float, rx: float, ry: float) -> QPainterPath:
    """A slightly lumpy oval, so it looks drawn by hand rather than by a compass."""
    import math
    path = QPainterPath()
    n = 72
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        wob = 1 + 0.025 * math.sin(3 * a + 0.7) + 0.018 * math.sin(5 * a + 2.1)
        x = cx + rx * wob * math.cos(a)
        y = cy + ry * wob * math.sin(a) + (18 if math.sin(a) > 0 else 0) * math.sin(a) ** 2  # heavier bottom
        path.moveTo(x, y) if i == 0 else path.lineTo(x, y)
    path.closeSubpath()
    return path


def draw(p: QPainter) -> None:
    """Flat colours, thick ink outline, a bit lopsided on purpose. Transparent background."""
    p.setRenderHint(QPainter.Antialiasing)
    ink = QColor("#1E1A24")
    green, shade = QColor("#5FCB3A"), QColor("#3E9A26")
    line = QPen(ink, 30, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    def horn(base_l, tip, base_r) -> QPainterPath:
        h = QPainterPath(QPointF(*base_l))
        h.quadTo(QPointF(base_l[0] + (tip[0] - base_l[0]) * 0.15, (base_l[1] + tip[1]) / 2), QPointF(*tip))
        h.quadTo(QPointF(base_r[0] + (tip[0] - base_r[0]) * 0.55, (base_r[1] + tip[1]) / 2 + 20),
                 QPointF(*base_r))
        h.closeSubpath()
        return h
    def curved_horn(base_l, tip, base_r, bend) -> QPainterPath:
        h = QPainterPath(QPointF(*base_l))
        h.cubicTo(QPointF(base_l[0] + bend, base_l[1] - 120), QPointF(tip[0] + bend * 0.4, tip[1] + 90),
                  QPointF(*tip))
        h.cubicTo(QPointF(tip[0] + bend * 0.1, tip[1] + 150), QPointF(base_r[0] + bend * 0.6, base_r[1] - 80),
                  QPointF(*base_r))
        h.closeSubpath()
        return h
    horns = [curved_horn((320, 340), (215, 70), (455, 285), -70),
             curved_horn((575, 280), (820, 85), (705, 335), 70)]
    body = _wobbly_blob(512, 560, 330, 300)
    cups = [QRectF(130, 470, 120, 200), QRectF(772, 462, 120, 200)]

    # white "sticker" edge so the ink outline still reads on dark backgrounds
    edge = QPen(QColor("#FFFDF7"), 84, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(edge)
    p.setBrush(QColor("#FFFDF7"))
    for h in horns:
        p.drawPath(h)
    p.drawPath(body)
    for c in cups:
        p.drawRoundedRect(c, 50, 50)
    p.drawArc(QRectF(170, 230, 684, 600), 15 * 16, 150 * 16)

    # horns (not quite symmetric)
    p.setPen(line)
    p.setBrush(QColor("#EDE3C8"))
    for h in horns:
        p.drawPath(h)

    # body
    p.setBrush(green)
    p.drawPath(body)
    # one flat shadow shape on the lower right, clipped to the body
    p.save()
    p.setClipPath(body)
    p.setPen(Qt.NoPen)
    p.setBrush(shade)
    p.drawEllipse(QRectF(560, 560, 420, 420))
    p.restore()
    p.setPen(line)
    p.setBrush(Qt.NoBrush)
    p.drawPath(body)

    # headphones: a band and two plain cups
    p.setPen(QPen(ink, 40, Qt.SolidLine, Qt.RoundCap))
    p.drawArc(QRectF(170, 230, 684, 600), 15 * 16, 150 * 16)
    p.setPen(line)
    p.setBrush(QColor("#E0245E"))
    for c in cups:
        p.drawRoundedRect(c, 50, 50)

    # one eye: red with a slit pupil under a heavy lid
    eye = QRectF(380, 385, 260, 210)
    p.setBrush(QColor("#FFD23F"))
    p.drawEllipse(eye)
    p.save()
    p.setClipRect(QRectF(380, 385, 260, 210))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#E0245E"))
    p.drawEllipse(QRectF(462, 418, 112, 150))
    p.setBrush(ink)
    p.drawRoundedRect(QRectF(507, 430, 22, 126), 11, 11)          # slit pupil
    p.setBrush(green)                                              # half-closed lid
    lid = QPainterPath(QPointF(360, 380))
    lid.lineTo(660, 380)
    lid.lineTo(660, 455)
    lid.quadTo(510, 520, 360, 470)
    lid.closeSubpath()
    p.drawPath(lid)
    p.restore()
    p.setPen(line)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(eye)
    # plain lid line
    p.setPen(QPen(ink, 30, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    lid_line = QPainterPath(QPointF(376, 470))
    lid_line.quadTo(510, 522, 644, 456)
    p.drawPath(lid_line)
    # low, angry brow slanting down towards the middle
    p.setPen(QPen(ink, 42, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(395, 335), QPointF(625, 385))

    # smirk, one corner up, one fang out
    p.setPen(line)
    p.setBrush(ink)
    m = QPainterPath(QPointF(390, 690))
    m.quadTo(520, 790, 670, 640)
    m.quadTo(540, 730, 390, 690)
    p.drawPath(m)
    p.setPen(QPen(ink, 12, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(QColor("#FFFDF7"))
    fang = QPainterPath(QPointF(568, 712))
    fang.lineTo(616, 690)
    fang.lineTo(606, 776)
    fang.closeSubpath()
    p.drawPath(fang)
    # glint on the fang
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("white"))
    p.drawEllipse(QRectF(594, 706, 11, 18))


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.scale(size / S, size / S)
    draw(p)
    p.end()
    return img


def main() -> None:
    QGuiApplication(sys.argv[:1])
    OUT.mkdir(parents=True, exist_ok=True)
    big = render(1024)
    big.save(str(OUT / "icon.png"))
    render(256).save(str(OUT / "icon.ico"))   # Windows scales it down for small sizes
    big.save(str(OUT / "icon.icns"))
    print(f"wrote icon.png, icon.ico, icon.icns to {OUT}")


if __name__ == "__main__":
    main()
