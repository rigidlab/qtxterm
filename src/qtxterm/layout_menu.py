"""The layouts to arrange a tab's panes in, each with a picture of itself."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QMenu, QWidget

from qtxterm import tiling

_CHOICES = {None: tiling.NO_LAYOUT, **tiling.LAYOUTS}
_ICON_SIZE = 16
# Enough panes for each layout to show what sets it apart.
_PANES_SHOWN = {
    tiling.COLUMNS: 3,
    tiling.ROWS: 3,
    tiling.GRID: 4,
    tiling.MAIN: 3,
    tiling.SPIRAL: 4,
}


def _rects(node: tiling.Node, area: QRectF) -> list[QRectF]:
    if not isinstance(node, tiling.Split):
        return [area]
    found = []
    count = len(node.parts)
    width = area.width() / count if node.side_by_side else area.width()
    height = area.height() if node.side_by_side else area.height() / count
    for i, part in enumerate(node.parts):
        left = area.left() + (i * width if node.side_by_side else 0)
        top = area.top() + (0 if node.side_by_side else i * height)
        found += _rects(part, QRectF(left, top, width, height))
    return found


def layout_icon(layout: str | None, colour: QColor) -> QIcon:
    """Drawn from the layout itself, so the two cannot disagree.

    An empty frame for no layout.
    """
    scale = 4  # Stays sharp on a high-density screen.
    pixmap = QPixmap(_ICON_SIZE * scale, _ICON_SIZE * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setPen(colour)
    area = QRectF(1, 1, _ICON_SIZE - 2, _ICON_SIZE - 2)
    node = tiling.tile(layout, _PANES_SHOWN[layout]) if layout else 0
    for rect in _rects(node, area):
        painter.drawRect(rect)
    painter.end()
    return QIcon(pixmap)


class LayoutMenu(QMenu):
    """Picks the layout the current tab is kept in, if any."""

    def __init__(self, title: str, tabs, parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self._tabs = tabs
        self._layout_actions = {}
        for layout, text in _CHOICES.items():
            action = self.addAction(text)
            action.setIconVisibleInMenu(True)
            action.triggered.connect(
                lambda _checked=False, name=layout: tabs.set_layout(name)
            )
            self._layout_actions[layout] = action
            if layout is None:
                self.addSeparator()
        self.aboutToShow.connect(self.refresh)

    def refresh(self) -> None:
        """Mark the current one, with pictures in the theme's colours."""
        colour = self.palette().color(QPalette.ColorRole.WindowText)
        for layout, action in self._layout_actions.items():
            action.setIcon(layout_icon(layout, colour))
            # In the column for keys, as Qt's own mark is drawn over the picture.
            mark = "\t\N{CHECK MARK}" if layout == self._tabs.layout_name() else ""
            action.setText(_CHOICES[layout] + mark)
            action.setEnabled(bool(self._tabs.panes_in_current_tab()))
