"""The Pane menu: everything that opens, arranges or closes panes."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QWidget

from qtxterm import shortcuts
from qtxterm.browser_widget import BrowserWidget
from qtxterm.terminal_tabs import PANE_BROWSER, PANE_TERMINAL, TerminalTabWidget

_DIRECTIONS = (
    ("Move Left", -1, 0, shortcuts.MOVE_PANE_LEFT),
    ("Move Right", 1, 0, shortcuts.MOVE_PANE_RIGHT),
    ("Move Up", 0, -1, shortcuts.MOVE_PANE_UP),
    ("Move Down", 0, 1, shortcuts.MOVE_PANE_DOWN),
)


class PaneMenu(QMenu):
    """Acts on the active pane. Shown in the menu bar and on right-click.

    In the menu bar too because a web page can replace its right-click menu,
    and a pane alone in its tab has no name strip to click.
    """

    def __init__(
        self, title: str, tabs: TerminalTabWidget, parent: QWidget | None = None
    ) -> None:
        super().__init__(title, parent)
        self._tabs = tabs
        right, down = Qt.Orientation.Horizontal, Qt.Orientation.Vertical

        # (entry, name, shortcut); refresh() writes the keys beside the name,
        # since they can be rebound while the app is running.
        self._with_keys: list[tuple[QAction, str, str]] = []

        def add(text: str, shortcut: str) -> QAction:
            action = self.addAction(text)
            self._with_keys.append((action, text, shortcut))
            return action

        self._split_actions = []
        for text, orientation, shortcut in (
            ("Split Right", right, shortcuts.SPLIT_RIGHT),
            ("Split Down", down, shortcuts.SPLIT_DOWN),
        ):
            action = add(text, shortcut)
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
        for text, dx, dy, shortcut in _DIRECTIONS:
            action = add(text, shortcut)
            action.triggered.connect(
                lambda _checked=False, x=dx, y=dy: tabs.move_active_pane(x, y)
            )
            self._move_actions.append((action, dx, dy))
        self._tab_menu = QMenu("Move to Tab", self)
        self.addMenu(self._tab_menu)
        self._new_tab_action = add("Move to New Tab", shortcuts.MOVE_PANE_NEW_TAB)
        self._new_tab_action.triggered.connect(
            lambda: tabs.move_pane_to_new_tab(tabs.active_pane())
        )
        self._rename_action = self.addAction("Rename...")
        self._rename_action.triggered.connect(self._rename)
        self.addSeparator()

        self._close_action = add("Close", shortcuts.CLOSE_PANE)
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

        for action, text, shortcut in self._with_keys:
            action.setText(tabs.menu_text(text, shortcut))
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
        # With two tabs both keys lead to the other one; show the first.
        neighbours = {}
        if tabs.count() > 1:
            here, count = tabs.currentIndex(), tabs.count()
            neighbours[(here - 1) % count] = shortcuts.MOVE_PANE_PREV_TAB
            neighbours[(here + 1) % count] = shortcuts.MOVE_PANE_NEXT_TAB
        for index in range(tabs.count()):
            if index == tabs.currentIndex():
                continue
            root = tabs.widget(index)
            # Doubled, or an & in a tab's name would become a mnemonic.
            text = tabs.tabText(index).replace("&", "&&")
            if index in neighbours:
                text = tabs.menu_text(text, neighbours[index])
            action = self._tab_menu.addAction(text)
            action.triggered.connect(
                lambda _checked=False, r=root: tabs.move_pane_to_tab(
                    tabs.active_pane(), r
                )
            )
        self._tab_menu.setEnabled(not self._tab_menu.isEmpty())
