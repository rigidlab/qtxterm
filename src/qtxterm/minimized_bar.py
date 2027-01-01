"""The bar under a tab with a button for each of its minimized panes."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QToolButton, QWidget

from qtxterm import shortcuts
from qtxterm.pane import PaneWidget
from qtxterm.terminal_tabs import TerminalTabWidget

_MAX_NAME_WIDTH = 200

_STEPS = {
    shortcuts.FOCUS_PANE_LEFT: -1,
    shortcuts.FOCUS_PANE_RIGHT: 1,
    shortcuts.FOCUS_PANE_DOWN: 0,  # Nothing further down.
}


class _MinimizedButton(QToolButton):
    """One pane's name, selected while it has the keyboard."""

    stepped = Signal(int)
    left = Signal()
    close_requested = Signal()

    def __init__(self, tabs: TerminalTabWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self._tabs = tabs
        # A click must not take the keyboard from the pane that comes back.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def event(self, event: QEvent) -> bool:
        # Accepting this is how a widget claims a key bound as a shortcut.
        if event.type() == QEvent.Type.ShortcutOverride and self._meaning(event):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        meaning = self._meaning(event)
        if meaning is None:
            super().keyPressEvent(event)
        else:
            meaning()

    def _meaning(self, event: QKeyEvent) -> Callable[[], None] | None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            plain = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            return self.click if plain == Qt.KeyboardModifier.NoModifier else None
        if event.key() == Qt.Key.Key_Escape:
            return self.left.emit
        if self._tabs.is_key_for(event, shortcuts.FOCUS_PANE_UP):
            return self.left.emit
        # Otherwise it would close the active pane, not the one selected.
        if self._tabs.is_key_for(event, shortcuts.CLOSE_PANE):
            return self.close_requested.emit
        for action, step in _STEPS.items():
            if self._tabs.is_key_for(event, action):
                return lambda: self.stepped.emit(step)
        return None

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self.hasFocus():
            return
        painter = QPainter(self)
        painter.setPen(QPen(self.palette().highlight().color(), 2))
        painter.drawRect(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        painter.end()


class MinimizedBar(QWidget):
    """Click a name to bring its pane back. Hidden when there are none.

    From the keyboard: down from the lowest pane selects the first name, left
    and right move along, Enter restores, and up or Escape goes back.
    """

    def __init__(self, tabs: TerminalTabWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tabs = tabs
        self._shown: list[tuple[PaneWidget, str]] = []
        # Or enough minimized panes would stop the window being made narrower.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(4, 2, 4, 2)
        self._row.setSpacing(4)
        tabs.panes_changed.connect(self.refresh)
        tabs.minimized_bar_entered.connect(self._enter)
        tabs.currentChanged.connect(lambda _index: self.refresh())
        self.refresh()

    def buttons(self) -> list[QToolButton]:
        return [
            self._row.itemAt(i).widget()
            for i in range(self._row.count())
            if self._row.itemAt(i).widget() is not None
        ]

    def refresh(self) -> None:
        shown = [(p, p.pane_label) for p in self._tabs.minimized_panes()]
        if shown != self._shown:
            selected = self._selected()
            self._shown = shown
            while self._row.count():
                widget = self._row.takeAt(0).widget()
                if widget is not None:
                    widget.hide()
                    # Later: this can be running from its own click.
                    widget.deleteLater()
            for pane, label in shown:
                self._row.addWidget(self._button(pane, label))
            self._row.addStretch(1)
            if selected is not None:
                self._select_pane(selected)
        # Out of the way in full screen, unless there is nothing else to see.
        covered = self._tabs.is_full_screen and bool(self._tabs.visible_panes())
        self.setVisible(bool(shown) and not covered)

    def _enter(self, pane: PaneWidget | None) -> None:
        if self.isHidden():
            return
        panes = [shown for shown, _label in self._shown]
        self._select(panes.index(pane) if pane in panes else 0)

    def _selected(self) -> PaneWidget | None:
        for (pane, _label), button in zip(self._shown, self.buttons(), strict=True):
            if button.hasFocus():
                return pane
        return None

    def _select(self, index: int) -> None:
        buttons = self.buttons()
        if 0 <= index < len(buttons):
            buttons[index].setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _select_pane(self, pane: PaneWidget) -> None:
        """Keep the selection across a rebuild, or give the keyboard back."""
        panes = [shown for shown, _label in self._shown]
        if pane in panes:
            self._select(panes.index(pane))
        else:
            self._leave()

    def _step(self, by: int) -> None:
        selected = self._selected()
        if selected is not None:
            panes = [pane for pane, _label in self._shown]
            self._select(panes.index(selected) + by)

    def _leave(self) -> None:
        active = self._tabs.active_pane()
        if active is not None:
            active.focus_pane()

    def _button(self, pane: PaneWidget, label: str) -> QToolButton:
        button = _MinimizedButton(self._tabs, self)
        elided = button.fontMetrics().elidedText(
            label, Qt.TextElideMode.ElideRight, _MAX_NAME_WIDTH
        )
        # Doubled, or an & in a name would become a mnemonic.
        button.setText(elided.replace("&", "&&"))
        button.setToolTip(f"Restore {label}")
        button.clicked.connect(lambda: self._tabs.restore_pane(pane))
        button.stepped.connect(self._step)
        button.left.connect(self._leave)
        button.close_requested.connect(lambda: self._tabs.close_pane(pane))
        return button
