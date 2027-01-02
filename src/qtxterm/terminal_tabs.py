from __future__ import annotations

import html
import itertools
from dataclasses import replace

from PySide6.QtCore import QEvent, QKeyCombination, QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QPainter, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QMenu,
    QSplitter,
    QTabWidget,
    QToolButton,
    QWidget,
)

from qtxterm import shortcuts, tiling
from qtxterm.appearance import (
    DEFAULT_FONT_SIZE,
    MAX_FONT_SIZE,
    MIN_FONT_SIZE,
    Appearance,
    AppearanceStore,
)
from qtxterm.arrangement import Arrangement, Division, TabLayout, arrangement_of
from qtxterm.browser_widget import BrowserWidget
from qtxterm.exit_prefs import PaneExitStore, should_close
from qtxterm.keybindings import KeybindingStore
from qtxterm.layout_menu import LayoutMenu, layout_icon
from qtxterm.pane import PaneWidget
from qtxterm.pane_drag import PaneDrag
from qtxterm.pane_splitter import PaneSplitter, show_only
from qtxterm.presets import STEP_RIGHT, STEP_TAB, macro_steps
from qtxterm.pty_backend import PtySession, default_shell
from qtxterm.shell_prefs import ShellPreferenceStore
from qtxterm.terminal_widget import TerminalWidget, shell_short_name

# What split_active() can put in a new pane.
PANE_TERMINAL = "terminal"
PANE_BROWSER = "browser"

# How far one press of a resize key moves a divider, in pixels.
_RESIZE_STEP = 30


class TerminalTabWidget(QTabWidget):
    """Tab container for TerminalWidgets, labelled tmux-style "{index}:{shell}".

    Shortcuts deliberately avoid plain Ctrl+W/Ctrl+T: Ctrl+W is bash/readline's
    "delete previous word", so binding it to "close tab" would break normal
    shell line-editing whenever a terminal has focus.
    """

    all_tabs_closed = Signal()
    # Panes came, went, moved, were renamed, minimized or brought back.
    panes_changed = Signal()
    # Asked to enter or leave full screen, which is up to the window.
    full_screen_toggled = Signal()
    # The keyboard goes to the minimized panes: to the one given, or the first.
    minimized_bar_entered = Signal(object)
    # Re-emitted from whichever tab was right-clicked, so listeners wire up
    # once here instead of per-tab.
    context_menu_requested = Signal(QPoint)
    # A web page was right-clicked: its own menu, to add to and show.
    page_menu_requested = Signal(QMenu, QPoint)

    def __init__(
        self,
        parent: QWidget | None = None,
        appearance_store: AppearanceStore | None = None,
        shell_store: ShellPreferenceStore | None = None,
        exit_store: PaneExitStore | None = None,
        keybinding_store: KeybindingStore | None = None,
    ) -> None:
        super().__init__(parent)
        self._shell_store = shell_store
        self._exit_store = exit_store
        self._keybinding_store = keybinding_store
        self._shortcuts: list[QShortcut] = []
        self._pane_drag = PaneDrag(self)
        self._minimized_count = itertools.count()
        self._full_screen = False
        # Two layers: the automatic name (shell name, or a browser tab's
        # host) and an optional user-set one that overrides it. Kept apart so
        # a rename isn't silently overwritten the next time the automatic name
        # changes, and so clearing a rename can fall back to something current.
        self._auto_titles: dict[QWidget, str] = {}
        self._custom_titles: dict[QWidget, str] = {}
        # Which pane was last focused inside each tab - a terminal or a
        # browser. "The active pane" has to be the one you last used, not an
        # arbitrary one: getting it wrong sends a sidebar command to the wrong
        # terminal, silently.
        self._focused_panes: dict[QWidget, PaneWidget] = {}
        # The tabs kept in a layout. Any other is divided up by hand.
        self._layouts: dict[QWidget, TabLayout] = {}
        self._appearance_store = appearance_store
        if self._appearance_store is not None:
            self._appearance_store.changed.connect(self._apply_appearance_to_all_tabs)

        self.setTabsClosable(True)
        self.setMovable(True)
        self.tabCloseRequested.connect(self.close_tab_at)
        self.tabBar().tabMoved.connect(lambda *_args: self._renumber())
        self.tabBarDoubleClicked.connect(self._prompt_rename)

        add_button = QToolButton(self)
        add_button.setText("+")
        add_button.setToolTip("New Tab (Ctrl+Shift+T)")
        add_button.clicked.connect(lambda: self.new_tab())
        self._layout_menu = LayoutMenu("Layout", self, self)
        self._layout_button = QToolButton(self)
        self._layout_button.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        self._layout_button.clicked.connect(self._show_layout_menu)
        self.currentChanged.connect(lambda _index: self._refresh_layout_button())
        corner = QWidget(self)
        row = QHBoxLayout(corner)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addWidget(self._layout_button)
        row.addWidget(add_button)
        self.setCornerWidget(corner, Qt.Corner.TopRightCorner)
        self._refresh_layout_button()

        self._install_shortcuts()
        if self._keybinding_store is not None:
            # Rebuilt rather than patched: working out which QShortcuts a
            # changed table implies is more code than simply making them all
            # again, and the set is small.
            self._keybinding_store.changed.connect(self._install_shortcuts)

        # focusChanged rather than an event filter per terminal: keyboard
        # focus inside a terminal lands on a Chromium child widget, not on the
        # TerminalWidget itself, so the owning terminal has to be found by
        # walking up from whatever actually took focus.
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._on_focus_changed)

    def paintEvent(self, event) -> None:
        """Tell an empty window, or an empty tab, how to get a terminal.

        With no tabs the widget is a blank rectangle, and the app now both
        starts and can end up in that state, so it needs to say what to do.
        So is a tab with all its panes minimized.
        """
        super().paintEvent(event)
        if self.visible_panes():
            return
        if self.count():
            restore, add = (
                shortcuts.display_sequence(next(iter(self._sequences_for(action)), ""))
                for action in (shortcuts.RESTORE_PANE, shortcuts.ADD_PANE)
            )
            hint = (
                "All panes are minimized\n\n"
                f"Click a name below to bring one back{restore and f', or {restore}'}\n"
                f"Pane → New Pane{add and f' ({add})'} to open another"
            )
        else:
            hint = (
                "No terminals open\n\n"
                "Ctrl+Shift+T for a new terminal, or the + button\n"
                "File → New Terminal for a specific shell"
            )
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(
            self.rect(),
            Qt.AlignmentFlag.AlignCenter,
            hint,
        )

    def _sequences_for(self, action: str) -> list[str]:
        # Through the store when there is one, so a user override wins;
        # straight from the table otherwise, which is what tests and
        # embedders get.
        if self._keybinding_store is not None:
            return self._keybinding_store.sequences_for(action)
        return shortcuts.sequences_for(action)

    def is_key_for(self, event: QKeyEvent, action: str) -> bool:
        """Whether a key press is one of those bound to `action`."""
        # macOS marks the arrows as keypad keys, which bindings do not.
        held = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        pressed = QKeySequence(QKeyCombination(held, Qt.Key(event.key())))
        return any(QKeySequence(s) == pressed for s in self._sequences_for(action))

    def menu_text(self, text: str, action: str) -> str:
        """`text` for a menu entry, with the keys that do the same beside it.

        As text after a tab rather than QAction.setShortcut(), which would
        bind the keys a second time and make Qt fire neither.
        """
        sequences = self._sequences_for(action)
        if not sequences:
            return text
        return f"{text}\t{shortcuts.display_sequence(sequences[0])}"

    def _install_shortcuts(self) -> None:
        """Bind every action, using the sequences chosen for this platform.

        Application context on purpose: a QShortcut is matched before the
        focused widget sees the key, which is what keeps the QTabBar from
        treating a bare arrow as "switch tab" while a pane has focus.
        """

        # Dispose of the previous set first, or every rebind would leave its
        # predecessor behind - still matched, still firing, and eventually
        # ambiguous with whatever replaced it.
        for stale in self._shortcuts:
            stale.setEnabled(False)
            stale.setParent(None)
            stale.deleteLater()
        self._shortcuts = []

        def bind(sequences: list[str], slot) -> list[QShortcut]:
            bound = []
            for sequence in sequences:
                shortcut = QShortcut(QKeySequence(sequence), self)
                shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
                shortcut.activated.connect(slot)
                bound.append(shortcut)
            return bound

        def register(action: str, slot, repeats: bool = True) -> None:
            bound = bind(self._sequences_for(action), slot)
            for shortcut in bound:
                shortcut.setAutoRepeat(repeats)
            self._shortcuts.extend(bound)

        register(shortcuts.NEW_TAB, lambda: self.new_tab())
        register(shortcuts.NEW_BROWSER_TAB, lambda: self.new_browser_tab())
        register(shortcuts.CLOSE_TAB, self._close_current_tab)
        register(shortcuts.NEXT_TAB, self._activate_next_tab)
        register(shortcuts.PREV_TAB, self._activate_prev_tab)
        register(
            shortcuts.SPLIT_RIGHT,
            lambda: self.split_active(Qt.Orientation.Horizontal),
        )
        register(
            shortcuts.SPLIT_DOWN,
            lambda: self.split_active(Qt.Orientation.Vertical),
        )
        register(shortcuts.CLOSE_PANE, self.close_active_pane)
        register(shortcuts.FIND, self.show_find_in_active)
        register(shortcuts.COPY, self.copy_in_active)
        register(shortcuts.PASTE, self.paste_in_active)
        register(shortcuts.ZOOM_IN, lambda: self.zoom_font(1))
        register(shortcuts.ZOOM_OUT, lambda: self.zoom_font(-1))
        register(shortcuts.ZOOM_RESET, self.reset_font_zoom)
        register(shortcuts.FOCUS_PANE_LEFT, lambda: self.focus_pane_in_direction(-1, 0))
        register(shortcuts.FOCUS_PANE_RIGHT, lambda: self.focus_pane_in_direction(1, 0))
        register(shortcuts.FOCUS_PANE_UP, lambda: self.focus_pane_in_direction(0, -1))
        register(shortcuts.FOCUS_PANE_DOWN, lambda: self.focus_pane_in_direction(0, 1))
        register(shortcuts.MOVE_PANE_LEFT, lambda: self.move_active_pane(-1, 0))
        register(shortcuts.MOVE_PANE_RIGHT, lambda: self.move_active_pane(1, 0))
        register(shortcuts.MOVE_PANE_UP, lambda: self.move_active_pane(0, -1))
        register(shortcuts.MOVE_PANE_DOWN, lambda: self.move_active_pane(0, 1))
        register(shortcuts.RESIZE_PANE_LEFT, lambda: self.resize_active_pane(-1, 0))
        register(shortcuts.RESIZE_PANE_RIGHT, lambda: self.resize_active_pane(1, 0))
        register(shortcuts.RESIZE_PANE_UP, lambda: self.resize_active_pane(0, -1))
        register(shortcuts.RESIZE_PANE_DOWN, lambda: self.resize_active_pane(0, 1))
        # Held down, it would flip the window back and forth many times a second.
        register(shortcuts.FULL_SCREEN, self.full_screen_toggled.emit, repeats=False)
        register(shortcuts.MAXIMIZE_PANE, lambda: self.toggle_maximized())
        register(shortcuts.MINIMIZE_PANE, lambda: self.minimize_pane())
        register(shortcuts.RESTORE_PANE, lambda: self.restore_pane())
        register(shortcuts.ARRANGE_PANES, lambda: self.next_layout())
        register(shortcuts.ADD_PANE, lambda: self.add_pane())
        register(shortcuts.MOVE_PANE_NEXT_TAB, lambda: self.move_active_pane_by_tab(1))
        register(shortcuts.MOVE_PANE_PREV_TAB, lambda: self.move_active_pane_by_tab(-1))
        register(
            shortcuts.MOVE_PANE_NEW_TAB,
            lambda: self.move_pane_to_new_tab(self.active_pane()),
        )
        for slot in shortcuts.TAB_SLOTS:
            register(
                shortcuts.tab_slot_action(slot),
                lambda checked=False, s=slot: self.activate_tab_slot(s),
            )
            register(
                shortcuts.move_pane_to_slot_action(slot),
                lambda checked=False, s=slot: self.move_active_pane_to_slot(s),
            )

    def _make_terminal(
        self,
        shell: str | list[str] | None = None,
        pty_session: PtySession | None = None,
        cwd: str | None = None,
    ) -> TerminalWidget:
        appearance = (
            self._appearance_store.current if self._appearance_store else Appearance()
        )
        # Resolved here rather than by callers: every route into a new tab
        # (the + button, Ctrl+Shift+T, macros, selection actions) passes
        # shell=None for "the default", and all of them should honour the
        # preference.
        if shell is None:
            shell = self.preferred_shell()
        widget = TerminalWidget(
            shell=shell, pty_session=pty_session, appearance=appearance, cwd=cwd
        )
        # Deliberately not wired to the tab label. Shells set wildly
        # different OSC titles - Git Bash sends
        # "MINGW64:/c/Users/dev/git/qtxterm", cmd sends its own full exe
        # path - which made tabs unreadably wide. The label stays the shell's
        # name; the live title goes in the tooltip so the cwd is still there
        # when you want it.
        widget.title_changed.connect(
            lambda title, w=widget: self._update_tab_tooltip(w, title)
        )
        self._wire_pane(widget)
        widget.process_exited.connect(
            lambda code, w=widget: self._on_process_exited(w, code)
        )
        return widget

    def new_tab(
        self,
        shell: str | list[str] | None = None,
        pty_session: PtySession | None = None,
    ) -> TerminalWidget:
        return self._add_tab(self._make_terminal(shell, pty_session))

    def new_browser_tab(self, url: str | None = None) -> BrowserWidget:
        """Open a web page in a tab alongside the terminals."""
        return self._add_tab(self._make_browser(url))

    def _make_browser(self, url: str | None = None) -> BrowserWidget:
        widget = BrowserWidget(url=url)
        # Unlike a terminal, a browser tab's live title is worth showing: the
        # host is short and is exactly what identifies the tab, where a
        # shell's OSC title was a full path. The page title goes in the
        # tooltip.
        #
        # Connected for panes as well as tabs, since a pane can become a tab
        # later. Both slots ignore a browser that is only part of its tab.
        widget.host_changed.connect(lambda host, w=widget: self._set_tab_title(w, host))
        # Its name in the bar of minimized panes, too.
        widget.host_changed.connect(lambda _host: self.panes_changed.emit())
        widget.title_changed.connect(
            lambda title, w=widget: self._update_tab_tooltip(w, title)
        )
        widget.page_menu_requested.connect(
            lambda menu, pos, w=widget: self._on_page_menu(w, menu, pos)
        )
        self._wire_pane(widget)
        return widget

    def _on_page_menu(self, browser: BrowserWidget, menu: QMenu, pos: QPoint) -> None:
        # First, since what gets added to the menu acts on the active pane.
        self.activate_pane(browser)
        self.page_menu_requested.emit(menu, pos)

    def _wire_pane(self, pane: PaneWidget) -> None:
        """What every pane needs, whatever is in it."""
        pane.context_menu_requested.connect(self.context_menu_requested)
        pane.strip_pressed.connect(lambda p=pane: self.activate_pane(p))
        # Deferred, so the pane is not taken apart inside its own click.
        pane.close_requested.connect(
            lambda p=pane: QTimer.singleShot(0, self, lambda: self.close_pane(p))
        )
        pane.minimize_requested.connect(lambda p=pane: self.minimize_pane(p))
        pane.maximize_requested.connect(lambda p=pane: self._on_maximize(p))
        self._pane_drag.watch(pane)

    def activate_pane(self, pane: PaneWidget) -> None:
        """Make `pane` the active one in its tab, and give it the keyboard."""
        index = self.tab_index_of(pane)
        if index == -1:
            return
        root = self.widget(index)
        self._focused_panes[root] = pane
        # First, since a hidden pane cannot take the keyboard, and hiding the
        # one that has it makes Qt pass it to whichever comes next.
        self._sync_pane_visibility(root)
        pane.focus_pane()
        self._focused_panes[root] = pane
        self._refresh_pane_indicators()

    def _add_tab(self, widget):
        self._auto_titles[widget] = widget.default_title
        index = self.addTab(widget, "")
        # Before it is shown, so a terminal starts at the size it keeps.
        self._refresh_pane_indicators()
        self.setCurrentIndex(index)
        self._renumber()
        # addTab leaves Qt's focus on the tab bar, so a brand new terminal
        # needs a click before it accepts a keystroke - and until that click,
        # arrow keys switch tabs instead.
        widget.focus_pane()
        self._schedule_background_refresh()
        return widget

    @staticmethod
    def _panes_in(container: QWidget | None) -> list[PaneWidget]:
        """Every pane inside a tab, in on-screen order.

        Walks the splitter tree rather than using findChildren, which returns
        creation order: pane numbers would otherwise stop matching
        left-to-right, top-to-bottom once a pane had been moved.
        """
        if container is None:
            return []
        if isinstance(container, PaneWidget):
            return [container]
        if isinstance(container, QSplitter):
            return [
                pane
                for i in range(container.count())
                for pane in TerminalTabWidget._panes_in(container.widget(i))
            ]
        return container.findChildren(PaneWidget)

    def _terminals_in(self, container: QWidget | None) -> list[TerminalWidget]:
        """Just the terminals - commands can only target those."""
        return [p for p in self._panes_in(container) if isinstance(p, TerminalWidget)]

    def _on_focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        # Any pane, not just terminals: clicking into a browser pane has to
        # make it the active one, or commands would still go to the terminal
        # you just left.
        pane = self._owning_pane(new)
        if pane is None:
            return
        for i in range(self.count()):
            if pane in self._panes_in(self.widget(i)):
                self._focused_panes[self.widget(i)] = pane
                self._refresh_pane_indicators()
                return

    @staticmethod
    def _owning_pane(widget: QWidget | None) -> PaneWidget | None:
        while widget is not None:
            if isinstance(widget, PaneWidget):
                return widget
            widget = widget.parentWidget()
        return None

    def _apply_appearance_to_all_tabs(self) -> None:
        appearance = self._appearance_store.current
        for i in range(self.count()):
            for pane in self._panes_in(self.widget(i)):
                pane.apply_appearance(appearance)
        # The name strip may have moved edge.
        self._refresh_pane_indicators()
        # A new image needs its slices recomputed; a new theme needs the veil
        # repainted over them.
        self._schedule_background_refresh()

    def close_tab_at(self, index: int) -> None:
        widget = self.widget(index)
        if widget is None:
            return
        # A pane being dragged may be in it, and would never be released.
        self._pane_drag.cancel()
        # Every pane, not the tab's root widget: once a tab is split its root
        # is a QSplitter, which has no shutdown(). Calling it there raised
        # before removeTab() ever ran, so the tab stayed open and its shells
        # were left running.
        for pane in self._panes_in(widget):
            pane.shutdown()
        self.removeTab(index)
        self._auto_titles.pop(widget, None)
        self._custom_titles.pop(widget, None)
        self._focused_panes.pop(widget, None)
        self._layouts.pop(widget, None)
        widget.deleteLater()

        if self.count() == 0:
            self.all_tabs_closed.emit()
            # Repaint so the empty-state hint replaces the last tab's content.
            self.update()
        else:
            self._renumber()

    def close_all_tabs(self) -> None:
        """Shut every tab down (PTYs, loading pages) as the window closes."""
        for i in range(self.count()):
            for pane in self._panes_in(self.widget(i)):
                pane.shutdown()

    def tab_index_of(self, widget: QWidget) -> int:
        """Which tab a widget lives in, however deeply nested. -1 if none."""
        for i in range(self.count()):
            root = self.widget(i)
            if widget is root or widget in self._panes_in(root):
                return i
        return -1

    def _replace_tab_widget(
        self, index: int, new_root: QWidget, old_root: QWidget | None = None
    ) -> None:
        """Swap a tab's root widget, keeping its label, tooltip and position.

        QTabWidget has no setWidget, so the tab is removed and re-inserted.
        The title maps are keyed by root widget, so they move across too -
        otherwise a renamed tab would lose its name the moment you split it.

        `old_root` is passed explicitly when the caller has already reparented
        it: adding a widget to a QSplitter removes it from the tab first, so
        by then self.widget(index) no longer names the widget whose titles
        need carrying over.
        """
        if old_root is None:
            old_root = self.widget(index)
        was_current = self.currentIndex() == index
        tooltip = self.tabToolTip(index)

        self.removeTab(index)
        for store in (self._auto_titles, self._custom_titles, self._layouts):
            if old_root in store:
                store[new_root] = store.pop(old_root)
        self._focused_panes.pop(old_root, None)

        self.insertTab(index, new_root, "")
        self.setTabToolTip(index, tooltip)
        if was_current:
            self.setCurrentIndex(index)
        self._renumber()

    def _pane_beside(
        self,
        pane: PaneWidget,
        kind: str | None = None,
        shell: str | list[str] | None = None,
        pty_session: PtySession | None = None,
        url: str | None = None,
    ) -> PaneWidget:
        """A fresh pane to put next to `pane`.

        With no `kind`, splitting means "another one of these": splitting a
        browser gives a browser, splitting a terminal gives a terminal.
        """
        if kind is None:
            kind = PANE_BROWSER if isinstance(pane, BrowserWidget) else PANE_TERMINAL
        if kind == PANE_BROWSER:
            return self._make_browser(url)
        # Splitting is "another one of these, here": the new pane starts in
        # the directory the old one is in, the way a split does in tmux or
        # Windows Terminal. Only shells that report their directory (see
        # shell_integration) have one to inherit; the rest start where a new
        # tab would.
        cwd = pane.current_directory if isinstance(pane, TerminalWidget) else None
        return self._make_terminal(shell, pty_session, cwd=cwd)

    def split_active(
        self,
        orientation: Qt.Orientation = Qt.Orientation.Horizontal,
        shell: str | list[str] | None = None,
        pty_session: PtySession | None = None,
        kind: str | None = None,
        url: str | None = None,
    ) -> PaneWidget | None:
        """Split the focused pane in two, returning the new pane.

        `kind` is PANE_TERMINAL or PANE_BROWSER, so a tab can mix the two;
        left out, the new pane is the same kind as the one being split.

        Horizontal puts the panes side by side, vertical stacks them - the
        orientation names the divider's axis of arrangement, matching
        QSplitter.
        """
        terminal = self._pane_to_divide()
        if terminal is None:
            return None

        index = self.tab_index_of(terminal)
        if index == -1:
            return None

        new_terminal = self._pane_beside(terminal, kind, shell, pty_session, url)
        self._insert_beside(terminal, new_terminal, orientation)
        return new_terminal

    def _pane_to_divide(self) -> PaneWidget | None:
        """The active pane or, with all minimized, the last of them."""
        return self.active_pane() or next(reversed(self.minimized_panes()), None)

    def _insert_beside(
        self,
        target: PaneWidget,
        pane: PaneWidget,
        orientation: Qt.Orientation,
        before: bool = False,
    ) -> None:
        """Put `pane`, which is in no tab, next to `target` and focus it.

        The two share the space `target` had. `before` puts the pane on the
        left of it, or above.
        """
        # Taking a pane out from under the pointer means its mouse button is
        # never seen to be released, which would leave the drag stuck.
        self._pane_drag.cancel()
        index = self.tab_index_of(target)
        pair = (pane, target) if before else (target, pane)
        self._put_back_maximized(self.widget(index))
        splitter = self._new_splitter(orientation)

        parent = target.parentWidget()
        if target is self.widget(index):
            # Detach the tab *before* reparenting: adding the terminal to the
            # splitter pulls it out of the tab widget's stack on its own, and
            # a removeTab() after that acts on an already-mangled tab, which
            # left the new pane hidden at zero width.
            was_current = self.currentIndex() == index
            tooltip = self.tabToolTip(index)
            self.removeTab(index)

            for member in pair:
                splitter.addWidget(member)

            for store in (self._auto_titles, self._custom_titles, self._layouts):
                if target in store:
                    store[splitter] = store.pop(target)
            self._focused_panes.pop(target, None)

            self.insertTab(index, splitter, "")
            self.setTabToolTip(index, tooltip)
            if was_current:
                self.setCurrentIndex(index)
            self._renumber()
        else:
            at = parent.indexOf(target)
            sizes = parent.sizes()
            share = parent.share_of(target)
            for member in pair:
                splitter.addWidget(member)
            parent.insertWidget(at, splitter)
            parent.set_share(splitter, share)
            # A minimized one has no size to pass on, only its share.
            parent.keep_sizes([] if target.is_minimized else sizes)

        # Both panes need showing, for two different reasons: a widget built
        # with no parent starts hidden, and removeTab() explicitly hides the
        # page it detaches. A hidden child of a splitter is laid out at zero
        # size, which is how a split ended up looking like it did nothing.
        splitter.show()
        for i in range(splitter.count()):
            splitter.widget(i).show()

        self._even_out(splitter)
        # Again once the layout has run: at this point the splitter has just
        # been inserted and has no geometry, so its extent is 0 and there is
        # nothing to divide yet.
        # Tied to the splitter, which another move may delete before then.
        QTimer.singleShot(0, splitter, lambda s=splitter: self._even_out(s))
        self._focused_panes[self.widget(index)] = pane
        layout = self._layouts.get(self.widget(index))
        if layout is not None:
            layout.order.insert(layout.order.index(target) + (not before), pane)
            self._tile(index, pane)
        self._refresh_pane_indicators()
        self._schedule_background_refresh()
        # Qt leaves focus on the tab bar after the tab surgery above, which
        # is worse than it sounds: the new pane looks active and swallows
        # nothing, while arrow keys reach the QTabBar and switch *tabs*. The
        # pane you just made is the one you want to type in, so focus it.
        pane.focus_pane()

    def _new_splitter(self, orientation: Qt.Orientation) -> PaneSplitter:
        splitter = PaneSplitter(orientation)
        # Moving a divider changes every sibling's slice of the background.
        splitter.splitterMoved.connect(
            lambda *_args: self.refresh_background_geometry()
        )
        return splitter

    @staticmethod
    def _even_out(splitter: QSplitter) -> None:
        """Give a splitter's panes equal space.

        Both halves are needed. setSizes() takes *pixels*, not ratios - the
        obvious setSizes([1, 1]) gives each pane one pixel and dumps the
        remainder into the last one, which is how the first pane ended up
        zero-width. And it can't be used alone either: right after a split the
        splitter may not be laid out yet, so its extent is still 0. Stretch
        factors cover that case, since they govern how space is shared
        whenever the layout does happen.
        """
        for i in range(splitter.count()):
            splitter.setStretchFactor(i, 1)
        extent = (
            splitter.width()
            if splitter.orientation() is Qt.Orientation.Horizontal
            else splitter.height()
        )
        if extent > 0 and splitter.count():
            share = extent // splitter.count()
            splitter.setSizes([share] * splitter.count())

    def move_active_pane(self, dx: int, dy: int) -> bool:
        """Swap the active pane with its neighbour in a direction.

        By where panes are on screen, like Alt+Arrow, so it also works
        between panes in different splits.
        """
        neighbour = self.pane_in_direction(dx, dy)
        if neighbour is None:
            return False
        return self.swap_panes(self.active_pane(), neighbour)

    def resize_active_pane(self, dx: int, dy: int) -> bool:
        """Move the active pane's nearest divider one step in a direction.

        The one to its right or below, or the one before it when it is the
        last, so an arrow always moves the divider the way it points.
        """
        part: QWidget | None = self.active_pane()
        while part is not None and isinstance(part.parentWidget(), PaneSplitter):
            splitter = part.parentWidget()
            if splitter.is_side_by_side is bool(dx) and splitter.move_divider_of(
                part, (dx or dy) * _RESIZE_STEP
            ):
                return True
            part = splitter
        return False

    def swap_panes(self, pane: PaneWidget, other: PaneWidget) -> bool:
        """Exchange two panes of one tab, and focus the first.

        Positions keep their sizes and the panes trade places, rather than
        each pane dragging its size along and shuffling the layout.
        """
        index = self.tab_index_of(pane)
        if pane is other or index == -1 or self.tab_index_of(other) != index:
            return False
        self._pane_drag.cancel()
        here, there = pane.parentWidget(), other.parentWidget()
        sizes = [(splitter, splitter.sizes()) for splitter in (here, there)]
        shares = here.share_of(pane), there.share_of(other)
        # Holds the first place while the panes change over.
        hole = QWidget()
        here.replaceWidget(here.indexOf(pane), hole)
        there.replaceWidget(there.indexOf(other), pane)
        here.replaceWidget(here.indexOf(hole), other)
        hole.deleteLater()
        here.set_share(other, shares[0])
        there.set_share(pane, shares[1])
        for moved in (pane, other):
            moved.show()
        for splitter, before in sizes:
            splitter.keep_sizes(before)
        layout = self._layouts.get(self.widget(index))
        if layout is not None:
            order = layout.order
            at, to = order.index(pane), order.index(other)
            order[at], order[to] = other, pane
        # Names follow position, so a swap reletters both panes.
        self.activate_pane(pane)
        self._schedule_background_refresh()
        return True

    def _detach_pane(self, pane: PaneWidget) -> None:
        """Take a pane out of its tab, still running, for it to go elsewhere.

        The tab goes too if that was its only pane.
        """
        self._pane_drag.cancel()
        index = self.tab_index_of(pane)
        root = self.widget(index)
        self._put_back_maximized(root)
        was_in_view = not pane.is_minimized
        pane.minimized_order = None
        if self._panes_in(root) == [pane]:
            self.removeTab(index)
            for store in (
                self._auto_titles,
                self._custom_titles,
                self._focused_panes,
                self._layouts,
            ):
                store.pop(root, None)
            pane.setParent(None)
            if root is not pane:
                root.deleteLater()
            self._renumber()
            return
        pane.setParent(None)
        self._after_leaving(index, pane, was_in_view)

    def move_pane_beside(
        self,
        pane: PaneWidget,
        target: PaneWidget,
        orientation: Qt.Orientation,
        before: bool = False,
    ) -> bool:
        """Move a pane next to another one, in this tab or a different one.

        It keeps its shell or page; only where it sits changes.
        """
        source, destination = self.tab_index_of(pane), self.tab_index_of(target)
        if pane is target or -1 in (source, destination):
            return False
        layout = self._layouts.get(self.widget(source))
        if source == destination and layout is not None:
            # Only its turn changes; the layout says where that is.
            layout.order.remove(pane)
            layout.order.insert(layout.order.index(target) + (not before), pane)
            pane.minimized_order = None
            self._put_back_maximized(self.widget(source))
            self._tile(source, pane)
            return True
        # Rearranging a tab should not rename it, though it empties and
        # refills it on the way.
        title = self._auto_titles.get(self.widget(source))
        self._detach_pane(pane)
        self._insert_beside(target, pane, orientation, before)
        index = self.tab_index_of(target)
        if source == destination and title is not None:
            self._set_tab_title(self.widget(index), title)
        self.setCurrentIndex(index)
        self.activate_pane(pane)
        return True

    def move_pane_to_tab(self, pane: PaneWidget | None, root: QWidget) -> bool:
        """Move a pane into another tab, beside the pane last used there.

        Takes the tab's root widget rather than its index, which would be
        out of date if a tab closed in the meantime.
        """
        index = self.indexOf(root)
        if pane is None or index in (-1, self.tab_index_of(pane)):
            return False
        panes = self._panes_in(root)
        target = self._focused_panes.get(root)
        if target not in panes:
            target = self._first_in_view(panes)
        return self.move_pane_beside(pane, target, Qt.Orientation.Horizontal)

    def move_active_pane_by_tab(self, step: int) -> bool:
        """Move the active pane `step` tabs along, wrapping like Ctrl+Tab.

        False if there is no other tab to move it to.
        """
        if self.count() < 2:
            return False
        root = self.widget((self.currentIndex() + step) % self.count())
        return self.move_pane_to_tab(self.active_pane(), root)

    def move_pane_to_new_tab(self, pane: PaneWidget | None) -> PaneWidget | None:
        """Pull a pane out into a tab of its own.

        The pane keeps its shell, scrollback and PTY; it just changes
        container. None if it already has a tab to itself.
        """
        index = -1 if pane is None else self.tab_index_of(pane)
        if index == -1 or self._panes_in(self.widget(index)) == [pane]:
            return None
        self._detach_pane(pane)
        self._add_tab(pane)
        pane.show()
        self._refresh_pane_indicators()
        return pane

    def close_active_pane(self) -> None:
        """Close the focused pane; the last pane closes the whole tab."""
        self.close_pane(self.active_pane())

    def close_pane(self, terminal: PaneWidget | None) -> None:
        """Close one pane; the last pane in a tab closes the tab.

        Takes the pane rather than assuming the focused one, because a shell
        that exits does so in whichever pane it was running - very often not
        the one you are looking at.
        """
        if terminal is None:
            return
        index = self.tab_index_of(terminal)
        if index == -1:
            return

        self._pane_drag.cancel()
        siblings = self._panes_in(self.widget(index))
        if len(siblings) <= 1:
            self.close_tab_at(index)
            return

        was_in_view = not terminal.is_minimized
        self._put_back_maximized(self.widget(index))
        terminal.shutdown()
        terminal.setParent(None)
        terminal.deleteLater()

        self._after_leaving(index, terminal, was_in_view)
        self._schedule_background_refresh()

    def _after_leaving(self, index: int, gone: PaneWidget, was_in_view: bool) -> None:
        """Let the other panes of a tab take the place of one that has left.

        The keyboard stays in the pane in use, if that is still there.
        """
        root = self.widget(index)
        active = self._focused_panes.get(root)
        in_view = self._visible_in(root)
        if active not in in_view:
            active = in_view[0] if in_view else None
        if active is None and was_in_view:
            # Nobody asked for an empty tab, so one comes back.
            active = self._panes_in(root)[0]
            active.minimized_order = None
        self._collapse_single_child_splitters(index)
        layout = self._layouts.get(self.widget(index))
        if layout is not None:
            layout.forget(gone)
        self._show_again(index, active)

    def _collapse_single_child_splitters(self, index: int) -> None:
        """Unwrap splitters left holding one pane, so the tree doesn't grow
        a chain of pointless single-child splitters as panes are closed."""
        while True:
            root = self.widget(index)
            stale = [
                s
                for s in ([root] if isinstance(root, QSplitter) else [])
                + root.findChildren(QSplitter)
                if s.count() == 1
            ]
            if not stale:
                # The tab may still carry the name of the pane that left.
                self._set_tab_title(root, self._panes_in(root)[0].default_title)
                return
            splitter = stale[0]
            survivor = splitter.widget(0)
            grandparent = None
            if splitter is self.widget(index):
                survivor.setParent(None)
                self._replace_tab_widget(index, survivor)
            else:
                grandparent = splitter.parentWidget()
                sizes = grandparent.sizes()
                at = grandparent.indexOf(splitter)
                grandparent.insertWidget(at, survivor)
                grandparent.set_share(survivor, grandparent.share_of(splitter))
            splitter.setParent(None)
            splitter.deleteLater()
            if grandparent is not None:
                # Its place, and all of it.
                grandparent.keep_sizes(sizes)

    # -- minimized, maximized and arranged panes ---------------------------

    @staticmethod
    def _first_in_view(panes: list[PaneWidget]) -> PaneWidget:
        return next((pane for pane in panes if not pane.is_minimized), panes[0])

    def _visible_in(self, root: QWidget | None) -> list[PaneWidget]:
        """The panes of a tab that are on show when the tab is."""
        panes = self._panes_in(root)
        maximized = [pane for pane in panes if pane.is_maximized]
        return maximized or [pane for pane in panes if not pane.is_minimized]

    def visible_panes(self) -> list[PaneWidget]:
        return self._visible_in(self.currentWidget())

    def minimized_panes(self) -> list[PaneWidget]:
        """Those of the current tab, longest minimized first."""
        panes = [p for p in self.panes_in_current_tab() if p.is_minimized]
        return sorted(panes, key=lambda pane: pane.minimized_order)

    def _put_back_maximized(self, root: QWidget | None) -> None:
        """Before panes are added, removed or rearranged, not after: while one
        covers the others, their splitters have no sizes worth keeping."""
        maximized = [pane for pane in self._panes_in(root) if pane.is_maximized]
        for pane in maximized:
            pane.is_maximized = False
        if maximized:
            self._sync_pane_visibility(root)

    def _others_in_view(self, pane: PaneWidget) -> list[PaneWidget]:
        """What would be left showing in its tab if `pane` were minimized."""
        root = self.widget(self.tab_index_of(pane))
        panes = [p for p in self._panes_in(root) if not p.is_minimized]
        return [p for p in panes if p is not pane]

    def can_minimize(self, pane: PaneWidget | None = None) -> bool:
        pane = pane or self.active_pane()
        return pane is not None and not pane.is_minimized

    def can_maximize(self, pane: PaneWidget | None = None) -> bool:
        pane = pane or self.active_pane()
        return pane is not None and (
            pane.is_maximized or bool(self._others_in_view(pane))
        )

    def minimize_pane(self, pane: PaneWidget | None = None) -> bool:
        """Put a pane, or the active one, away while it keeps running.

        The panes around it take its space until it is restored. After the
        last one, the tab says how to get them back.
        """
        pane = pane or self.active_pane()
        if not self.can_minimize(pane):
            return False
        self._pane_drag.cancel()
        index = self.tab_index_of(pane)
        root = self.widget(index)
        others = self._others_in_view(pane)
        self._put_back_maximized(root)
        active = self._focused_panes.get(root)
        pane.minimized_order = next(self._minimized_count)
        if active not in others:
            active = others[0] if others else None
        self._show_again(index, active)
        if active is None and index == self.currentIndex():
            self.minimized_bar_entered.emit(pane)
        self._schedule_background_refresh()
        return True

    def restore_pane(self, pane: PaneWidget | None = None) -> bool:
        """Bring a minimized pane back to where it was, and go to it.

        With none given, the last one minimized in the current tab.
        """
        if pane is None:
            pane = next(reversed(self.minimized_panes()), None)
        if pane is None or not pane.is_minimized or self.tab_index_of(pane) == -1:
            return False
        index = self.tab_index_of(pane)
        self._pane_drag.cancel()
        self._put_back_maximized(self.widget(index))
        pane.minimized_order = None
        self.setCurrentIndex(index)
        self._show_again(index, pane)
        self._schedule_background_refresh()
        return True

    def _on_maximize(self, pane: PaneWidget) -> None:
        if self._full_screen:
            self.full_screen_toggled.emit()
        else:
            self.toggle_maximized(pane)

    @property
    def is_full_screen(self) -> bool:
        return self._full_screen

    def set_full_screen(self, on: bool) -> None:
        """Show panes and nothing else, for a window that is in full screen."""
        self._full_screen = on
        self.tabBar().setVisible(not on)
        self.cornerWidget(Qt.Corner.TopRightCorner).setVisible(not on)
        self._refresh_pane_indicators()
        self._schedule_background_refresh()

    def toggle_maximized(self, pane: PaneWidget | None = None) -> bool:
        """Give a pane, or the active one, its whole tab - or put it back."""
        pane = pane or self.active_pane()
        if not self.can_maximize(pane) or pane.is_minimized:
            return False
        self._pane_drag.cancel()
        maximize = not pane.is_maximized
        self._put_back_maximized(self.widget(self.tab_index_of(pane)))
        pane.is_maximized = maximize
        self.activate_pane(pane)
        self._schedule_background_refresh()
        return True

    def layout_name(self) -> str | None:
        """The layout the current tab is kept in, None if there is none."""
        layout = self._layouts.get(self.currentWidget())
        return layout.name if layout else None

    def set_layout(self, name: str | None) -> bool:
        """Keep the current tab in one of tiling.LAYOUTS, or in none.

        Panes are laid out again whenever one comes, goes, or moves. None
        goes back to how they were before a layout was picked.
        """
        active = self.active_pane()
        index, root = self.currentIndex(), self.currentWidget()
        if root is None:
            return False
        layout = self._layouts.get(root)
        if name is None and layout is None:
            return False
        self._put_back_maximized(root)
        if name is None:
            before = layout.undone(root.width(), root.height())
            del self._layouts[root]
            if before is None:
                self._show_again(index, active)  # Nothing to go back to.
            else:
                self._rebuild(index, before, active)
            return True
        if layout is None:
            layout = TabLayout(name, self._panes_in(root), arrangement_of(root))
            self._layouts[root] = layout
        layout.name = name
        if name == tiling.MAIN and active is not None:
            layout.order.remove(active)
            layout.order.insert(0, active)
        self._tile(index, active)
        return True

    def next_layout(self) -> bool:
        return self.set_layout(tiling.next_layout(self.layout_name()))

    def add_pane(
        self,
        shell: str | list[str] | None = None,
        pty_session: PtySession | None = None,
    ) -> PaneWidget | None:
        """Open a terminal wherever there is a place for one.

        That is last in the tab's layout or, without a layout, half of the
        active pane, divided across its longer side.
        """
        active = self._pane_to_divide()
        if active is None:
            return None
        layout = self._layouts.get(self.currentWidget())
        self._put_back_maximized(self.currentWidget())
        if layout is None:
            is_wide = active.width() >= active.height()
            return self.split_active(
                Qt.Orientation.Horizontal if is_wide else Qt.Orientation.Vertical,
                shell=shell,
                pty_session=pty_session,
                kind=PANE_TERMINAL,
            )
        pane = self._pane_beside(active, PANE_TERMINAL, shell, pty_session)
        self._insert_beside(layout.order[-1], pane, Qt.Orientation.Horizontal)
        return pane

    def _show_again(self, index: int, active: PaneWidget | None) -> None:
        """Bring a tab in line after panes came, went, or were minimized."""
        root = self.widget(index)
        if root in self._layouts:
            self._tile(index, active)
        elif len(panes := self._panes_in(root)) == 1:
            self._rebuild(index, panes[0], active)
        else:
            self._activate(active)

    def _activate(self, pane: PaneWidget | None) -> None:
        """activate_pane(), or take the keyboard from a tab with none in view."""
        if pane is not None:
            self.activate_pane(pane)
            return
        self._refresh_pane_indicators()
        if not self.visible_panes():
            self.setFocus()
        self.update()

    def _tile(self, index: int, active: PaneWidget | None) -> None:
        """Lay a tab out afresh, in the layout it is kept in."""
        self._rebuild(index, self._layouts[self.widget(index)].tiled(), active)

    def _rebuild(
        self, index: int, arrangement: Arrangement, active: PaneWidget | None
    ) -> None:
        """Divide a tab up as told, which must name each of its panes once."""
        self._pane_drag.cancel()
        if isinstance(arrangement, PaneWidget) and arrangement.is_minimized:
            # A tab always shows its root, so it has to be something else.
            arrangement = Division(True, [arrangement], [1.0])
        old_root = self.widget(index)
        if isinstance(old_root, PaneWidget) and arrangement is not old_root:
            # Its tab would go with it if it were moved out first.
            root = self._build(Division(True, [], []))
            root.resize(old_root.size())
            self._replace_tab_widget(index, root)
            root.addWidget(old_root)
            root.set_shares(arrangement.shares)
        elif arrangement is not old_root:
            root = self._build(arrangement)
            root.resize(old_root.size())
            self._replace_tab_widget(index, root)
            old_root.setParent(None)
            old_root.deleteLater()
            for widget in (*root.findChildren(PaneSplitter), *self._panes_in(root)):
                if not (isinstance(widget, PaneWidget) and widget.is_minimized):
                    widget.show()
        self._activate(active)
        if isinstance(arrangement, Division):
            root.apply_all_shares()
            # Again once laid out, as in _insert_beside.
            QTimer.singleShot(0, root, root.apply_all_shares)
        self._schedule_background_refresh()

    def _build(self, arrangement: Arrangement) -> QWidget:
        if not isinstance(arrangement, Division):
            return arrangement
        splitter = self._new_splitter(
            Qt.Orientation.Horizontal
            if arrangement.side_by_side
            else Qt.Orientation.Vertical
        )
        for part in arrangement.parts:
            splitter.addWidget(self._build(part))
        splitter.set_shares(arrangement.shares)
        return splitter

    def _show_layout_menu(self) -> None:
        button = self._layout_button
        self._layout_menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    def _refresh_layout_button(self) -> None:
        colour = self.palette().color(QPalette.ColorRole.WindowText)
        layout = self.layout_name()
        self._layout_button.setIcon(layout_icon(layout, colour))
        self._layout_button.setText(tiling.LAYOUTS.get(layout, tiling.NO_LAYOUT))
        self._layout_button.setToolTip("How this tab arranges its panes")

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        # Not from the constructor of the base class, before there is one.
        if event.type() == QEvent.Type.PaletteChange and hasattr(
            self, "_layout_button"
        ):
            self._refresh_layout_button()

    def _sync_pane_visibility(self, root: QWidget) -> None:
        """Show and hide panes to match what they say about themselves."""
        panes = self._panes_in(root)
        if len(self._visible_in(root)) == len(panes) == 1:
            panes[0].is_maximized = False
        show_only(root, set(self._visible_in(root)))

    def _refresh_pane_indicators(self) -> None:
        """Name every pane, and frame those in a split.

        With several panes in a tab, each needs a boundary and "which one will
        this command go to?" needs an answer. A pane alone is always it.
        """
        appearance = (
            self._appearance_store.current if self._appearance_store else Appearance()
        )
        for i in range(self.count()):
            self._sync_pane_visibility(self.widget(i))
            panes = self._panes_in(self.widget(i))
            in_view = len(self._visible_in(self.widget(i)))
            active = self._focused_panes.get(self.widget(i))
            for number, pane in enumerate(panes, start=1):
                pane.in_full_screen = self._full_screen
                pane.set_pane_state(
                    in_view > 1,
                    in_view == 1 or pane is active,
                    number,
                    appearance,
                )
        self._refresh_layout_button()
        self.panes_changed.emit()

    def preferred_shell(self) -> str | list[str] | None:
        """The configured default shell, or None to let the OS decide."""
        return self._shell_store.resolve() if self._shell_store else None

    def default_shell_name(self) -> str:
        """Short name of the shell a new tab would open, e.g. 'bash'.

        Selection Actions targeting a new tab need it to know how to feed a
        file to stdin, which differs per shell.
        """
        preferred = self.preferred_shell()
        if preferred is None:
            return shell_short_name(default_shell())
        command = preferred if isinstance(preferred, str) else preferred[0]
        return shell_short_name(command)

    def run_in_active(self, lines: list[str]) -> None:
        """Send each line to the active terminal's PTY. No-op if there's no tab."""
        terminal = self.active_terminal()
        if terminal is None:
            return
        for line in lines:
            terminal.send_command(line)

    def run_in_new_tab(
        self,
        shell: str | list[str] | None,
        lines: list[str],
        pty_session: PtySession | None = None,
    ) -> TerminalWidget:
        """Open a new tab and feed it `lines` once its PTY has actually started."""
        widget = self.new_tab(shell=shell, pty_session=pty_session)
        self._feed_when_ready(widget, lines)
        return widget

    def feed_terminal(self, widget: TerminalWidget, lines: list[str]) -> None:
        """Send `lines` to one particular terminal, once its PTY is up.

        Public because a caller can hold on to a terminal and write to it
        repeatedly - the cron scheduler keeps a tab per job and feeds the
        same one on every run.
        """
        self._feed_when_ready(widget, lines)

    @staticmethod
    def _feed_when_ready(widget: TerminalWidget, lines: list[str]) -> None:
        def _feed() -> None:
            for line in lines:
                widget.send_command(line)

        widget.run_when_ready(_feed)

    def run_macro(
        self, lines: list[str], shell: str | list[str] | None = None
    ) -> list[PaneWidget]:
        """Run a Macro, which may lay itself out across tabs and panes.

        The first step always opens a tab; each later step opens a tab of its
        own or splits the one before it, per the separator that introduced it
        (see presets.macro_steps). A Macro with no separators is one step, so
        it behaves exactly as it did before this existed.

        Splits chain off the pane just created rather than the tab's first
        one - "right then down" gives a column beside the original, which is
        what reading it top to bottom suggests.

        A browser step opens a page instead of a shell, and waits for it to
        come up, since the usual reason for one is a server the same Macro
        has only just started.
        """
        opened: list[PaneWidget] = []
        for step in macro_steps(lines):
            url = step.lines[0] if step.browser else None
            if step.placement == STEP_TAB or not opened:
                if step.browser:
                    widget = self.new_browser_tab(url)
                else:
                    widget = self.run_in_new_tab(shell, step.lines)
            else:
                orientation = (
                    Qt.Orientation.Horizontal
                    if step.placement == STEP_RIGHT
                    else Qt.Orientation.Vertical
                )
                widget = self.split_active(
                    orientation,
                    shell=shell,
                    kind=PANE_BROWSER if step.browser else PANE_TERMINAL,
                    url=url,
                )
                if widget is None:
                    continue
                if not step.browser:
                    self._feed_when_ready(widget, step.lines)
            if step.browser:
                widget.wait_for_server()
            opened.append(widget)
        return opened

    def active_pane(self) -> PaneWidget | None:
        """The pane you last used in the current tab - terminal or browser."""
        current = self.currentWidget()
        if isinstance(current, PaneWidget):
            return current
        # One in view, always: what is typed or run must land where it shows.
        panes = self._visible_in(current)
        remembered = self._focused_panes.get(current)
        if remembered in panes:
            return remembered
        return panes[0] if panes else None

    def active_terminal(self) -> TerminalWidget | None:
        """The active pane, but only if it is a terminal.

        Callers that send commands (sidebar, Command submenu, Selection
        Actions) must not write into a web page, so a focused browser pane
        yields None rather than falling back to some other terminal in the
        tab - that would run your command somewhere you weren't looking.
        """
        pane = self.active_pane()
        return pane if isinstance(pane, TerminalWidget) else None

    def pane_rect(self, pane: PaneWidget) -> QRect:
        """A pane's geometry in this widget's coordinates.

        Mapped rather than read directly so panes nested at different depths
        of the splitter tree are comparable with each other.
        """
        return QRect(pane.mapTo(self, pane.rect().topLeft()), pane.size())

    def panes_in_current_tab(self) -> list[PaneWidget]:
        return self._panes_in(self.currentWidget())

    def focus_pane_in_direction(self, dx: int, dy: int) -> PaneWidget | None:
        """Move the keyboard to the neighbouring pane in a direction.

        Below the lowest are the minimized ones, in their bar.
        """
        best = self.pane_in_direction(dx, dy)
        if best is not None:
            self.activate_pane(best)
        elif dy > 0 and self.minimized_panes():
            self.minimized_bar_entered.emit(None)
        return best

    def pane_in_direction(self, dx: int, dy: int) -> PaneWidget | None:
        """The active pane's neighbour in a direction, if it has one.

        Geometry, not tree order: `dx`/`dy` are a unit direction and panes are
        compared by where they sit on screen, so Alt+Right in a nested split
        lands on the pane genuinely to the right rather than on whatever comes
        next in the splitter tree.

        The nearest wins, measured across the gap between the two edges that
        face each other: every pane directly alongside is one divider away,
        and anything further off is behind one of those. Between several
        alongside, the one sharing most of the edge wins, then the top-left
        one, so a tie always resolves the same way.

        Distance has to come first. Ranked by shared edge, a full-height pane
        two columns away beat the half-height ones in between. And it has to
        be the gap, not the distance between centres, which depends on the
        size of the panes and can flip when a divider moves a pixel.
        """
        current = self.active_pane()
        panes = self.visible_panes()
        if current is None or len(panes) < 2:
            return None

        origin = self.pane_rect(current)
        best: PaneWidget | None = None
        best_score: tuple[int, int, int, int] | None = None
        for pane in panes:
            if pane is current:
                continue
            rect = self.pane_rect(pane)
            if dx:
                gap = (
                    rect.left() - origin.right()
                    if dx > 0
                    else origin.left() - rect.right()
                )
                overlap = min(rect.bottom(), origin.bottom()) - max(
                    rect.top(), origin.top()
                )
            else:
                gap = (
                    rect.top() - origin.bottom()
                    if dy > 0
                    else origin.top() - rect.bottom()
                )
                overlap = min(rect.right(), origin.right()) - max(
                    rect.left(), origin.left()
                )
            # Strictly beyond us in the direction asked for, and sharing at
            # least some edge - a pane diagonally opposite is not "to the
            # right", and stepping to it would be a jump nobody predicted.
            if gap <= 0 or overlap <= 0:
                continue
            score = (gap, -overlap, rect.top(), rect.left())
            if best_score is None or score < best_score:
                best, best_score = pane, score

        return best

    def _on_process_exited(self, terminal: TerminalWidget, exit_code: int) -> None:
        """Close the pane whose shell just exited, if the preference says so.

        Deferred to the next turn of the event loop rather than closed here:
        this runs from the PTY's own `exited` signal, and deleting the widget
        that owns the object currently emitting is how you get a crash rather
        than a closed pane. The pane is also re-checked at that point, since
        a tab closed in the meantime would leave nothing to act on.
        """
        if self._exit_store is None:
            return
        if not should_close(
            self._exit_store.current, exit_code, terminal.was_left_by_user
        ):
            return
        QTimer.singleShot(0, lambda: self._close_exited_pane(terminal))

    def _close_exited_pane(self, terminal: TerminalWidget) -> None:
        if self.tab_index_of(terminal) == -1:
            return
        self.close_pane(terminal)

    def refresh_background_geometry(self) -> None:
        """Push every terminal pane its rectangle within its own tab.

        Cheap enough to do for all tabs rather than only the visible one: a
        background tab that is resized while hidden would otherwise paint a
        stale slice the moment you switched to it.
        """
        for index in range(self.count()):
            page = self.widget(index)
            if page is None:
                continue
            for pane in self._panes_in(page):
                if not isinstance(pane, TerminalWidget):
                    continue
                # The view, not the pane: the pane's border margin is not part
                # of the page, so using it would shift every slice by two
                # pixels and leave visible seams between panes.
                origin = pane.view_origin_in(page)
                pane.set_background_geometry(
                    origin.x(), origin.y(), page.width(), page.height()
                )

    def _schedule_background_refresh(self) -> None:
        """Refresh now and again after the layout settles.

        A pane inserted into a splitter has no geometry yet, so the immediate
        pass would push zeros; the deferred one catches the real numbers. The
        same trick, and the same reason, as _even_out.
        """
        self.refresh_background_geometry()
        QTimer.singleShot(0, self.refresh_background_geometry)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._schedule_background_refresh()

    def copy_in_active(self) -> bool:
        """Copy the focused terminal's selection. False if there was none.

        Returning rather than always swallowing the key matters for the
        macOS binding: there Cmd+C is copy, and with nothing selected the
        sensible thing is to do nothing at all rather than clear the
        clipboard.
        """
        terminal = self.active_terminal()
        return bool(terminal and terminal.copy_selection())

    def paste_in_active(self) -> None:
        """Paste into the focused terminal, honouring bracketed paste.

        Routed through the terminal rather than written to the PTY directly
        so a multi-line clipboard arrives as a paste, not as a series of
        typed commands with their newlines acted on.
        """
        terminal = self.active_terminal()
        if terminal is not None:
            terminal.paste_from_clipboard()

    def zoom_font(self, steps: int) -> int | None:
        """Grow or shrink the terminal font, and remember it.

        Saved through the appearance store rather than pushed straight at the
        open terminals, so it survives a restart and reaches panes opened
        later - the same path the Preferences font size uses, which also
        means the shell is told its new grid size rather than left wrapping
        to the old width.
        """
        if self._appearance_store is None:
            return None
        current = self._appearance_store.current
        size = max(MIN_FONT_SIZE, min(current.font_size + steps, MAX_FONT_SIZE))
        if size == current.font_size:
            return size
        self._appearance_store.save(replace(current, font_size=size))
        return size

    def reset_font_zoom(self) -> int | None:
        """Back to the default font size, not to whatever Preferences last held.

        There is only one stored size, so zooming *is* editing the
        preference; without a fixed point to return to, Ctrl+0 would have
        nothing to mean.
        """
        if self._appearance_store is None:
            return None
        current = self._appearance_store.current
        if current.font_size != DEFAULT_FONT_SIZE:
            self._appearance_store.save(replace(current, font_size=DEFAULT_FONT_SIZE))
        return DEFAULT_FONT_SIZE

    def _slot_index(self, slot: int) -> int:
        """The tab a slot stands for, or -1 if there is no such tab."""
        last = self.count() - 1
        if slot >= shortcuts.LAST_TAB_SLOT:
            return last
        return slot if slot <= last else -1

    def move_active_pane_to_slot(self, slot: int) -> bool:
        """Move the active pane into the tab activate_tab_slot() would open."""
        index = self._slot_index(slot)
        if index == -1:
            return False
        return self.move_pane_to_tab(self.active_pane(), self.widget(index))

    def activate_tab_slot(self, slot: int) -> bool:
        """Switch to the tab labelled `slot`, counting from 0 as the labels do.

        The last slot means the *last* tab whatever its number, following
        browsers and Windows Terminal, so it keeps working once there are
        more tabs than slots.
        """
        index = self._slot_index(slot)
        if index == -1:
            return False
        self.setCurrentIndex(index)
        pane = self.active_pane()
        if pane is not None:
            pane.focus_pane()
        return True

    def show_find_in_active(self) -> None:
        """Open the find bar in the focused pane, if that pane is a terminal.

        No-op on a browser pane, for the same reason commands are: there is
        no scrollback to search, and silently searching some other terminal in
        the tab would put the bar somewhere you weren't looking.
        """
        terminal = self.active_terminal()
        if terminal is not None:
            terminal.show_find()

    def _set_tab_title(self, widget, title: str) -> None:
        """Update the automatic name. A user rename still wins over it.

        Ignored for a pane in a split: only a tab's root widget names it.
        """
        if self.indexOf(widget) == -1:
            return
        self._auto_titles[widget] = title
        self._renumber()

    def tab_title(self, index: int) -> str:
        """The name shown for a tab, without the index prefix."""
        widget = self.widget(index)
        return self._custom_titles.get(widget) or self._auto_titles.get(widget, "")

    def rename_tab(self, index: int, name: str) -> None:
        """Give a tab a user-chosen name; blank restores the automatic one."""
        widget = self.widget(index)
        if widget is None:
            return
        stripped = name.strip()
        if stripped:
            self._custom_titles[widget] = stripped
        else:
            self._custom_titles.pop(widget, None)
        self._renumber()

    def _prompt_rename(self, index: int) -> None:
        # -1 is a double-click on empty tab bar space, not on a tab.
        if index < 0:
            return
        name, accepted = QInputDialog.getText(
            self,
            "Rename Tab",
            "Tab name (leave blank to restore the default):",
            text=self.tab_title(index),
        )
        if accepted:
            self.rename_tab(index, name)

    def _update_tab_tooltip(self, widget, title: str) -> None:
        """Show the shell's own title, as text rather than as markup.

        Anything running in the terminal can set this - including a remote
        host over SSH - and Qt renders a tooltip as rich text whenever the
        string looks like markup. An OSC title of "<b>bank.com</b>" would
        then be drawn as formatted text rather than shown for what it is, so
        it is escaped on the way in.
        """
        index = self.indexOf(widget)
        if index != -1:
            self.setTabToolTip(index, html.escape(title))

    def _renumber(self) -> None:
        for i in range(self.count()):
            self.setTabText(i, f"{i}:{self.tab_title(i)}")

    def _close_current_tab(self) -> None:
        index = self.currentIndex()
        if index != -1:
            self.close_tab_at(index)

    def _activate_next_tab(self) -> None:
        if self.count() > 0:
            self.setCurrentIndex((self.currentIndex() + 1) % self.count())

    def _activate_prev_tab(self) -> None:
        if self.count() > 0:
            self.setCurrentIndex((self.currentIndex() - 1) % self.count())
