"""The Pane menu: everything that opens, arranges or closes panes."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu, QWidget

from qtxterm.browser_widget import BrowserWidget
from qtxterm.terminal_tabs import PANE_BROWSER, PANE_TERMINAL, TerminalTabWidget

_DIRECTIONS = (
    ("Move Left", -1, 0),
    ("Move Right", 1, 0),
    ("Move Up", 0, -1),
    ("Move Down", 0, 1),
)


class PaneMenu(QMenu):
    """Acts on the active pane. Shown in the menu bar and on right-click.

    In the menu bar too because right-clicking a web page shows the page's
    own menu, and a pane alone in its tab has no name strip to click.
    """

    def __init__(
        self, title: str, tabs: TerminalTabWidget, parent: QWidget | None = None
    ) -> None:
        super().__init__(title, parent)
        self._tabs = tabs
        right, down = Qt.Orientation.Horizontal, Qt.Orientation.Vertical

        self._split_actions = []
        for text, orientation in (("Split Right", right), ("Split Down", down)):
            action = self.addAction(text)
            action.triggered.connect(
                lambda _checked=False, o=orientation: tabs.split_active(o)
            )
            self._split_actions.append(action)
        # The same split with the other kind of pane; refresh() names it.
        self._other_kind_actions = []
        for side, orientation in (("Right", right), ("Down", down)):
            action = self.addAction("")
            action.triggered.connect(
                lambda _checked=False, o=orientation: tabs.split_active(
                    o, kind=self._other_kind()
                )
            )
            self._other_kind_actions.append((side, action))
        self.addSeparator()

        self._move_actions = []
        for text, dx, dy in _DIRECTIONS:
            action = self.addAction(text)
            action.triggered.connect(
                lambda _checked=False, x=dx, y=dy: tabs.move_active_pane(x, y)
            )
            self._move_actions.append((action, dx, dy))
        self._tab_menu = QMenu("Move to Tab", self)
        self.addMenu(self._tab_menu)
        self._new_tab_action = self.addAction("Move to New Tab")
        self._new_tab_action.triggered.connect(
            lambda: tabs.move_pane_to_new_tab(tabs.active_pane())
        )
        self._rename_action = self.addAction("Rename...")
        self._rename_action.triggered.connect(self._rename)
        self.addSeparator()

        self._close_action = self.addAction("Close")
        self._close_action.triggered.connect(tabs.close_active_pane)

        self.aboutToShow.connect(self.refresh)
        self.refresh()

    def _other_kind(self) -> str:
        browsing = isinstance(self._tabs.active_pane(), BrowserWidget)
        return PANE_TERMINAL if browsing else PANE_BROWSER

    def _rename(self) -> None:
        pane = self._tabs.active_pane()
        if pane is not None:
            pane.prompt_rename()

    def refresh(self) -> None:
        """Offer only what the active pane can do right now."""
        tabs = self._tabs
        has_pane = tabs.active_pane() is not None
        in_split = len(tabs.panes_in_current_tab()) > 1

        for action in (*self._split_actions, self._close_action):
            action.setEnabled(has_pane)
        kind = "Terminal" if self._other_kind() == PANE_TERMINAL else "Browser"
        for side, action in self._other_kind_actions:
            action.setText(f"{kind} {side}")
            action.setEnabled(has_pane)
        for action, dx, dy in self._move_actions:
            action.setEnabled(tabs.pane_in_direction(dx, dy) is not None)
        self._new_tab_action.setEnabled(in_split)
        # The name is only shown in a split, so renaming a lone pane would
        # look like it did nothing.
        self._rename_action.setEnabled(in_split)

        self._tab_menu.clear()
        for index in range(tabs.count()):
            if index == tabs.currentIndex():
                continue
            root = tabs.widget(index)
            # Doubled, or an & in a tab's name would become a mnemonic.
            action = self._tab_menu.addAction(tabs.tabText(index).replace("&", "&&"))
            action.triggered.connect(
                lambda _checked=False, r=root: tabs.move_pane_to_tab(
                    tabs.active_pane(), r
                )
            )
        self._tab_menu.setEnabled(not self._tab_menu.isEmpty())
