"""Look and feel matching the design mockups: flat surfaces, hairline borders,
rounded cards, outline buttons and soft coloured pills. Follows the OS light/dark mode."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate


@dataclass(frozen=True)
class Palette:
    page: str
    surface: str
    text: str
    muted: str
    border: str
    border_strong: str
    hover: str
    selected: str
    accent: str
    pills: dict  # kind -> (background, text)


LIGHT = Palette(
    page="#f5f5f4", surface="#ffffff", text="#1f1f1e", muted="#6b6b68",
    border="rgba(0,0,0,0.10)", border_strong="rgba(0,0,0,0.22)",
    hover="rgba(0,0,0,0.05)", selected="rgba(0,0,0,0.08)", accent="#185FA5",
    pills={"warn": ("#FAEEDA", "#854F0B"), "ok": ("#EAF3DE", "#3B6D11"),
           "accent": ("#E6F1FB", "#0C447C"), "danger": ("#FCEBEB", "#A32D2D")},
)
DARK = Palette(
    page="#141414", surface="#1f1f1f", text="#ededec", muted="#9a9a97",
    border="rgba(255,255,255,0.10)", border_strong="rgba(255,255,255,0.22)",
    hover="rgba(255,255,255,0.06)", selected="rgba(255,255,255,0.12)", accent="#85B7EB",
    pills={"warn": ("#412402", "#FAC775"), "ok": ("#173404", "#C0DD97"),
           "accent": ("#042C53", "#B5D4F4"), "danger": ("#501313", "#F7C1C1")},
)


def current() -> Palette:
    app = QApplication.instance()
    if app is not None and app.styleHints().colorScheme() == Qt.ColorScheme.Dark:
        return DARK
    return LIGHT


def stylesheet(p: Palette) -> str:
    return f"""
    QMainWindow, QWidget#page {{ background: {p.page}; }}
    QWidget {{ color: {p.text}; font-size: 13px; }}
    QToolBar {{ background: {p.page}; border: none; padding: 8px 10px; spacing: 6px; }}
    QToolBar QToolButton, QPushButton {{
        background: transparent; border: 1px solid {p.border_strong}; border-radius: 8px;
        padding: 5px 11px; }}
    QToolButton::menu-indicator {{ image: none; width: 0; }}
    QWidget#sidebar QToolButton {{ border: 1px solid {p.border_strong}; border-radius: 12px; padding: 3px 12px; }}
    QToolBar QToolButton:hover, QPushButton:hover {{ background: {p.hover}; }}
    QToolBar QToolButton:pressed, QPushButton:pressed {{ background: {p.selected}; }}
    QToolBar QToolButton:disabled, QPushButton:disabled {{ color: {p.muted}; }}
    QLineEdit, QComboBox {{
        background: {p.surface}; border: 1px solid {p.border_strong}; border-radius: 8px;
        padding: 5px 8px; min-height: 20px; }}
    QLineEdit:focus, QComboBox:focus {{ border-color: {p.accent}; }}
    QFrame#card {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 12px; }}
    QFrame#card QLabel {{ background: transparent; }}
    QLabel#muted {{ color: {p.muted}; font-size: 12px; }}
    QLabel#title {{ font-size: 15px; font-weight: 600; }}
    QLabel#bigValue {{ font-size: 20px; font-weight: 600; }}
    QLabel#section {{ color: {p.muted}; font-size: 12px; }}
    QWidget#panel QLabel#reason, QLabel#reason {{ background: {p.pills['warn'][0]}; color: {p.pills['warn'][1]};
        border-radius: 8px; padding: 6px 8px; font-size: 12px; }}
    QWidget#panel QLabel#pill , QLabel#pill {{ background: {p.pills['warn'][0]}; color: {p.pills['warn'][1]};
        border-radius: 8px; padding: 2px 8px; font-size: 12px; }}
    QTableView {{
        background: {p.page}; border: 1px solid {p.border}; border-radius: 12px;
        gridline-color: transparent; selection-background-color: {p.selected};
        selection-color: {p.text}; alternate-background-color: {p.surface}; }}
    QTableView::item {{ border-bottom: 1px solid {p.border}; padding: 0 6px; }}
    QTableView::item:selected {{ background: {p.selected}; color: {p.text}; }}
    QTableView#candidates {{ border: none; border-radius: 0; }}
    QHeaderView::section {{
        background: {p.page}; color: {p.muted}; border: none;
        border-bottom: 1px solid {p.border}; padding: 6px 6px; text-align: left; font-size: 12px; font-weight: 500; }}
    QWidget#sidebar {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 12px; }}
    QWidget#sidebar QLabel {{ background: transparent; }}
    QTreeWidget#sidebarTree {{ background: transparent; border: none; outline: 0; }}
    QTreeWidget#sidebarTree::item {{ background: transparent; }}
    QPushButton#chip {{ border-radius: 12px; padding: 3px 10px; font-size: 12px; }}
    QPushButton#chip:checked {{ background: {p.text}; color: {p.surface}; border-color: {p.text}; }}
    QLabel#viewTitle {{ font-size: 20px; font-weight: 600; padding: 4px 2px; }}
    QWidget#panel {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 12px; }}
    QWidget#panel QLabel {{ background: transparent; }}
    QFrame#card {{ background: {p.page}; border: 1px solid {p.border}; border-radius: 12px; }}
    QPushButton#addBtn {{ border-radius: 5px; padding: 0; font-weight: 600; }}
    QFrame#updateBanner {{ background: {p.pills['accent'][0]}; border-radius: 10px; }}
    QFrame#updateBanner QLabel {{ color: {p.pills['accent'][1]}; background: transparent; }}
    QFrame#dropZone {{ border: 1.5px dashed {p.border_strong}; border-radius: 12px; background: transparent; }}
    QLabel#dropIcon {{ font-size: 22px; color: {p.muted}; }}
    QPushButton#checkPill {{ background: {p.pills['warn'][0]}; color: {p.pills['warn'][1]};
        border: none; border-radius: 8px; padding: 4px 10px; font-size: 12px; }}
    QPushButton#checkPill:checked {{ background: {p.pills['warn'][1]}; color: {p.pills['warn'][0]}; }}
    QPushButton#link {{ border: none; padding: 0; text-align: left; background: transparent; }}
    QPushButton#link:hover {{ color: {p.accent}; text-decoration: underline; }}
    QWidget#panel QLabel#pill_ok, QLabel#pill_ok {{ background: {p.pills['ok'][0]}; color: {p.pills['ok'][1]}; border-radius: 6px; padding: 1px 7px; font-size: 11px; }}
    QWidget#panel QLabel#pill_accent, QLabel#pill_accent {{ background: {p.pills['accent'][0]}; color: {p.pills['accent'][1]}; border-radius: 6px; padding: 1px 7px; font-size: 11px; }}
    QWidget#panel QLabel#pill_warn, QLabel#pill_warn {{ background: {p.pills['warn'][0]}; color: {p.pills['warn'][1]}; border-radius: 6px; padding: 1px 7px; font-size: 11px; }}
    QWidget#panel QLabel#pill_danger, QLabel#pill_danger {{ background: {p.pills['danger'][0]}; color: {p.pills['danger'][1]}; border-radius: 6px; padding: 1px 7px; font-size: 11px; }}
    QToolButton#more {{ border: 1px solid {p.border_strong}; border-radius: 8px; padding: 4px 10px; }}
    QSplitter::handle {{ background: transparent; width: 12px; height: 12px; }}
    QStatusBar {{ background: {p.page}; color: {p.muted}; }}
    QStatusBar QLabel {{ color: {p.muted}; font-size: 12px; }}
    QProgressBar {{ border: none; background: {p.hover}; border-radius: 3px; max-height: 6px; }}
    QProgressBar::chunk {{ background: {p.accent}; border-radius: 3px; }}
    QCheckBox {{ spacing: 6px; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
    QScrollBar::handle:vertical {{ background: {p.border_strong}; border-radius: 3px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    """


# The first of these that is installed on the computer is used; otherwise the system font.
# (Fonts aren't bundled: Expressway is a commercial Typodermic font, install it yourself.)
PREFERRED_FONTS = ("Expressway",)


NARROW_FONT_BUMP = 2  # px added to every font size when a preferred (narrow) font is used


def scale_font_sizes(css: str, bump: int) -> str:
    import re
    return re.sub(r"font-size:\s*(\d+)px", lambda m: f"font-size: {int(m.group(1)) + bump}px", css)


def smaller_font(font, by_px: int = 2):
    """A copy of `font` a little smaller. Stylesheet fonts are set in px (pointSize is then -1)."""
    from PySide6.QtGui import QFont
    f = QFont(font)
    if font.pixelSize() > 0:
        f.setPixelSize(max(10, font.pixelSize() - by_px))
    else:
        f.setPointSizeF(max(7.5, font.pointSizeF() - by_px * 0.75))
    return f


def pick_font_family(available: list[str]) -> str | None:
    lower = {f.lower(): f for f in available}
    for want in PREFERRED_FONTS:
        if want.lower() in lower:
            return lower[want.lower()]
        for name, real in lower.items():  # e.g. "Expressway Rg" / "Expressway Free"
            if name.startswith(want.lower()):
                return real
    return None


def apply(app: QApplication) -> Palette:
    from PySide6.QtGui import QFontDatabase
    p = current()
    app.setStyle("Fusion")  # consistent base on Windows and macOS; the stylesheet does the rest
    family = pick_font_family(QFontDatabase.families())
    css = stylesheet(p)
    if family:
        f = app.font()
        f.setFamily(family)
        app.setFont(f)
        css = scale_font_sizes(css, NARROW_FONT_BUMP)  # narrow fonts read small at the same px
    app.setStyleSheet(css)
    return p


class PillDelegate(QStyledItemDelegate):
    """Draws a cell as optional text followed by rounded pills.

    The model provides pills via `pills_role` as a list of (label, kind) and decides
    whether the plain text is shown too via `text_role` (None = pills only)."""

    def __init__(self, pills_role: int, text_role: int, parent=None):
        super().__init__(parent)
        self.pills_role = pills_role
        self.text_role = text_role

    def paint(self, painter: QPainter, option, index) -> None:
        pills = index.data(self.pills_role) or []
        if not pills:
            super().paint(painter, option, index)
            return
        p = current()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor(0, 0, 0, 20) if p is LIGHT else QColor(255, 255, 255, 30))
        x = option.rect.x() + 6
        cy = option.rect.center().y()
        text = index.data(self.text_role)
        if text:
            painter.setPen(QColor(p.text))
            painter.drawText(QRectF(x, option.rect.y(), option.rect.width() - 12, option.rect.height()),
                             Qt.AlignVCenter | Qt.AlignLeft, text)
            x += painter.fontMetrics().horizontalAdvance(text) + 6
        font = smaller_font(option.font)
        painter.setFont(font)
        fm = painter.fontMetrics()
        for label, kind in pills:
            bg, fg = p.pills.get(kind, p.pills["accent"])
            w = fm.horizontalAdvance(label) + 12
            h = fm.height() + 4
            if x + w > option.rect.right():
                break
            rect = QRectF(x, cy - h / 2, w, h)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(bg))
            painter.drawRoundedRect(rect, 6, 6)
            painter.setPen(QColor(fg))
            painter.drawText(rect, Qt.AlignCenter, label)
            x += w + 4
        painter.restore()
