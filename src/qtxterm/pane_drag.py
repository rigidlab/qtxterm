"""Dragging a pane by its name strip to somewhere else in the window."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPalette, QPen, QShortcut
from PySide6.QtWidgets import QApplication, QWidget

from qtxterm.pane import PaneWidget

if TYPE_CHECKING:
    from qtxterm.terminal_tabs import TerminalTabWidget

# Dropping in the middle of a pane swaps with it; nearer an edge than this
# fraction of its size, the dragged pane goes on that side of it.
EDGE_FRACTION = 0.3

LEFT = "left"
RIGHT = "right"
UP = "up"
DOWN = "down"


def drop_side(rect: QRect, pos: QPoint) -> str | None:
    """Which edge of `rect` a drop at `pos` is near, or None for the middle."""
    x = (pos.x() - rect.left()) / max(rect.width(), 1)
    y = (pos.y() - rect.top()) / max(rect.height(), 1)
    distances = {LEFT: x, RIGHT: 1 - x, UP: y, DOWN: 1 - y}
    side = min(distances, key=distances.get)
    return side if distances[side] < EDGE_FRACTION else None


def side_rect(rect: QRect, side: str | None) -> QRect:
    """The part of `rect` a pane dropped on `side` would take over."""
    half_width, half_height = rect.width() // 2, rect.height() // 2
    return {
        LEFT: rect.adjusted(0, 0, -half_width, 0),
        RIGHT: rect.adjusted(half_width, 0, 0, 0),
        UP: rect.adjusted(0, 0, 0, -half_height),
        DOWN: rect.adjusted(0, half_height, 0, 0),
    }.get(side, rect)


@dataclass(frozen=True)
class Drop:
    """What letting go here would do, and how to show it."""

    rect: QRect
    label: str
    perform: Callable[[], object]


class DropOverlay(QWidget):
    """The highlight over wherever the pane would land."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._label = ""
        self.hide()

    def show_drop(self, drop: Drop | None) -> None:
        if drop is None:
            self.hide()
            return
        self._label = drop.label
        self.setGeometry(drop.rect)
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        fill = QColor(accent)
        fill.setAlpha(110)
        painter.setPen(QPen(accent, 2))
        painter.setBrush(fill)
        painter.drawRect(self.rect().adjusted(1, 1, -1, -1))
        painter.setPen(self.palette().color(QPalette.ColorRole.HighlightedText))
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._label)


class PaneDrag(QObject):
    """Follows one pane at a time from its name strip to where it is dropped.

    Plain mouse events rather than Qt's drag-and-drop: a web view accepts
    drops itself, so a real drag over a pane would be offered to the page in
    it. The pane pressed on keeps receiving the mouse until it is released,
    wherever the pointer goes, which is all this needs.
    """

    def __init__(self, tabs: TerminalTabWidget) -> None:
        super().__init__(tabs)
        self._tabs = tabs
        self._pane: PaneWidget | None = None
        self._overlay = DropOverlay(tabs)
        # Enabled only during a drag, or it would take Escape from every
        # program in every terminal. A shortcut because the keyboard is
        # usually in a web view, and not an event filter on the application:
        # that crashes, handing Python Chromium's own short-lived objects.
        self._escape = QShortcut(QKeySequence(Qt.Key.Key_Escape), tabs)
        self._escape.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._escape.setEnabled(False)
        self._escape.activated.connect(self.cancel)

    def watch(self, pane: PaneWidget) -> None:
        pane.drag_moved.connect(lambda pos, p=pane: self._on_moved(p, pos))
        pane.drag_finished.connect(lambda pos, p=pane: self._on_finished(p, pos))

    @property
    def is_active(self) -> bool:
        return self._pane is not None

    def cancel(self) -> None:
        """Forget the drag, leaving every pane where it is."""
        if self._pane is None:
            return
        self._pane.cancel_drag()
        self._pane = None
        self._overlay.hide()
        self._escape.setEnabled(False)
        QApplication.restoreOverrideCursor()

    def _on_moved(self, pane: PaneWidget, pos: QPoint) -> None:
        if self._pane is None:
            self._pane = pane
            QApplication.setOverrideCursor(Qt.CursorShape.ClosedHandCursor)
            self._escape.setEnabled(True)
        self._overlay.show_drop(self.drop_at(pane, pane.mapTo(self._tabs, pos)))

    def _on_finished(self, pane: PaneWidget, pos: QPoint) -> None:
        if self._pane is None:
            return
        drop = self.drop_at(pane, pane.mapTo(self._tabs, pos))
        self.cancel()
        if drop is not None:
            drop.perform()

    def drop_at(self, pane: PaneWidget, pos: QPoint) -> Drop | None:
        """What dropping `pane` at `pos` (in the tab widget) would do."""
        tabs = self._tabs
        if not tabs.rect().contains(pos):
            return None
        bar = tabs.tabBar()
        if pos.y() < bar.geometry().bottom():
            index = bar.tabAt(bar.mapFrom(tabs, pos))
            if index == -1:
                if len(tabs.panes_in_current_tab()) == 1:
                    return None  # It already has a tab of its own.
                strip = QRect(0, 0, tabs.width(), bar.height())
                strip.setLeft(min(bar.geometry().right(), tabs.width() - 90))
                return Drop(strip, "New tab", lambda: tabs.move_pane_to_new_tab(pane))
            if index == tabs.currentIndex():
                return None
            rect = bar.tabRect(index).translated(bar.pos())
            root = tabs.widget(index)
            return Drop(rect, "Move", lambda: tabs.move_pane_to_tab(pane, root))

        for target in tabs.panes_in_current_tab():
            if target is not pane and tabs.pane_rect(target).contains(pos):
                return self._drop_on_pane(pane, target, pos)
        return None

    def _drop_on_pane(self, pane: PaneWidget, target: PaneWidget, pos: QPoint) -> Drop:
        tabs = self._tabs
        rect = tabs.pane_rect(target)
        side = drop_side(rect, pos)
        if side is None:
            return Drop(rect, "Swap", lambda: tabs.swap_panes(pane, target))
        orientation = (
            Qt.Orientation.Horizontal
            if side in (LEFT, RIGHT)
            else Qt.Orientation.Vertical
        )
        return Drop(
            side_rect(rect, side),
            "Move here",
            lambda: tabs.move_pane_beside(
                pane, target, orientation, before=side in (LEFT, UP)
            ),
        )
