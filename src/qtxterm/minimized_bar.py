"""The bar under a tab with a button for each of its minimized panes."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QToolButton, QWidget

from qtxterm.pane import PaneWidget
from qtxterm.terminal_tabs import TerminalTabWidget

_MAX_NAME_WIDTH = 200


class MinimizedBar(QWidget):
    """Click a name to bring its pane back. Hidden when there are none."""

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
        self.setVisible(bool(shown))

    def _button(self, pane: PaneWidget, label: str) -> QToolButton:
        button = QToolButton(self)
        elided = button.fontMetrics().elidedText(
            label, Qt.TextElideMode.ElideRight, _MAX_NAME_WIDTH
        )
        # Doubled, or an & in a name would become a mnemonic.
        button.setText(elided.replace("&", "&&"))
        button.setToolTip(f"Restore {label}")
        # The keyboard belongs in the pane that comes back, not here.
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(lambda: self._tabs.restore_pane(pane))
        return button
