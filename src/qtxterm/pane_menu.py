"""The Pane menu: everything that opens, arranges or closes panes."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QWidget

from qtxterm import shortcuts
from qtxterm.browser_widget import BrowserWidget
from qtxterm.layout_menu import LayoutMenu
from qtxterm.terminal_tabs import PANE_BROWSER, PANE_TERMINAL, TerminalTabWidget

_DIRECTIONS = (
    ("Move Left", -1, 0, shortcuts.MOVE_PANE_LEFT),
    ("Move Right", 1, 0, shortcuts.MOVE_PANE_RIGHT),
    ("Move Up", 0, -1, shortcuts.MOVE_PANE_UP),
    ("Move Down", 0, 1, shortcuts.MOVE_PANE_DOWN),
)


class PaneMenu(QMenu):
    """Acts on the active pane. Shown in the menu bar and on right-click.

    In the menu bar too because a web page can replace its right-click menu.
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

        self._add_action = add("New Pane", shortcuts.ADD_PANE)
        self._add_action.triggered.connect(lambda: tabs.add_pane())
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

        self._maximize_action = add("Maximize", shortcuts.MAXIMIZE_PANE)
        self._maximize_action.triggered.connect(lambda: tabs.toggle_maximized())
        self._full_screen_action = add("Full Screen", shortcuts.FULL_SCREEN)
        self._full_screen_action.triggered.connect(tabs.full_screen_toggled)
        self._minimize_action = add("Minimize", shortcuts.MINIMIZE_PANE)
        self._minimize_action.triggered.connect(lambda: tabs.minimize_pane())
        self._restore_action = add("Restore Last Minimized", shortcuts.RESTORE_PANE)
        self._restore_action.triggered.connect(lambda: tabs.restore_pane())
        self._layout_menu = LayoutMenu("Layout", tabs, self)
        self.addMenu(self._layout_menu)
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
        # All of them can be minimized, and a new one still find a place.
        has_tab = bool(tabs.panes_in_current_tab())
        in_split = len(tabs.panes_in_current_tab()) > 1

        for action, text, shortcut in self._with_keys:
            action.setText(tabs.menu_text(text, shortcut))
        for action in (self._add_action, *self._split_actions):
            action.setEnabled(has_tab)
        self._close_action.setEnabled(has_pane)
        kind = "Terminal" if self._other_kind() == PANE_TERMINAL else "Browser"
        for side, action in self._other_kind_actions:
            action.setText(f"{kind} {side}")
            action.setEnabled(has_tab)
        for action, dx, dy in self._move_actions:
            action.setEnabled(tabs.pane_in_direction(dx, dy) is not None)
        self._new_tab_action.setEnabled(in_split)
        self._rename_action.setEnabled(has_pane)
        if has_pane and tabs.active_pane().is_maximized:
            self._maximize_action.setText(
                tabs.menu_text("Put Back", shortcuts.MAXIMIZE_PANE)
            )
        self._maximize_action.setEnabled(tabs.can_maximize())
        if tabs.is_full_screen:
            self._full_screen_action.setText(
                tabs.menu_text("Leave Full Screen", shortcuts.FULL_SCREEN)
            )
        self._full_screen_action.setEnabled(has_pane or tabs.is_full_screen)
        self._minimize_action.setEnabled(tabs.can_minimize())
        self._restore_action.setEnabled(bool(tabs.minimized_panes()))
        self._layout_menu.setEnabled(has_tab)

        self._tab_menu.clear()
        for index in range(tabs.count()):
            if index == tabs.currentIndex():
                continue
            root = tabs.widget(index)
            # Doubled, or an & in a tab's name would become a mnemonic.
            text = tabs.tabText(index).replace("&", "&&")
            if index < shortcuts.LAST_TAB_SLOT:
                slot = index
            elif index == tabs.count() - 1:
                slot = shortcuts.LAST_TAB_SLOT
            else:
                slot = None
            if slot is not None:
                text = tabs.menu_text(text, shortcuts.move_pane_to_slot_action(slot))
            action = self._tab_menu.addAction(text)
            action.triggered.connect(
                lambda _checked=False, r=root: tabs.move_pane_to_tab(
                    tabs.active_pane(), r
                )
            )
        self._tab_menu.setEnabled(not self._tab_menu.isEmpty())
