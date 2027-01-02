from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QLockFile, QPoint, QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QInputDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from qtxterm import shortcuts
from qtxterm.about_dialog import AboutDialog
from qtxterm.appearance import AppearanceStore
from qtxterm.branding import app_icon
from qtxterm.cron import CronStore
from qtxterm.cron_menu import CronMenu
from qtxterm.cron_scheduler import CronScheduler
from qtxterm.cron_status import CronStatusLabel
from qtxterm.exit_prefs import PaneExitStore
from qtxterm.help_dialog import HelpDialog
from qtxterm.instance import (
    DEFAULT_INSTANCE,
    InstanceNameError,
    claim_instance,
    same_instance,
    validate_instance_name,
)
from qtxterm.keybindings import KeybindingStore
from qtxterm.keybindings_dialog import KeybindingsDialog
from qtxterm.menu_prefs import ContextMenuOrderStore
from qtxterm.minimized_bar import MinimizedBar
from qtxterm.pane import PaneWidget
from qtxterm.pane_menu import PaneMenu
from qtxterm.preferences_dialog import PreferencesDialog
from qtxterm.preset_menu import (
    CommandsMenu,
    MacrosMenu,
    SelectionMenu,
    TerminalContextMenu,
)
from qtxterm.presets import PresetStore
from qtxterm.qt_theme import apply_qt_theme
from qtxterm.shell_prefs import ShellPreferenceStore
from qtxterm.shells import known_shells
from qtxterm.sidebar import CommandSidebar
from qtxterm.terminal_tabs import TerminalTabWidget
from qtxterm.webengine import prepare_window
from qtxterm.window_state import make_settings

_GEOMETRY_KEY = "window/geometry"
_DOCK_STATE_KEY = "window/dockState"


def window_title(instance: str | None, wanted: str | None) -> str:
    """The name a window runs jobs for, so two windows can be told apart.

    Plain for the default instance: that is what one ordinary window is, and
    a name in its title would only be noise.
    """
    if instance is not None:
        if same_instance(instance, DEFAULT_INSTANCE):
            return "qtxterm"
        return f"qtxterm - {instance}"
    if wanted is not None:
        return f"qtxterm - no cron ({wanted!r} is open elsewhere)"
    return "qtxterm"


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings: QSettings | None = None,
        instance: str | None = None,
        wanted: str | None = None,
        lock: QLockFile | None = None,
        lock_dir: Path | None = None,
    ) -> None:
        """`instance` is the name this window holds and runs cron jobs for.

        None means it runs none: either it asked for `wanted` and another
        window already holds that, or - with `wanted` None too - it was built
        by a test or an embedder, which should not fire the user's real jobs.

        `lock` is what holds `instance`, kept here for the window's lifetime
        so a rename can swap it; `lock_dir` is where a rename looks for one.
        """
        super().__init__()
        self._settings = settings or make_settings()
        self._instance_lock = lock
        self._lock_dir = lock_dir
        self._wanted_instance = wanted
        self.setWindowTitle(window_title(instance, wanted))
        # Also set per-window, not just on QApplication: keeps the title bar
        # icon correct for windows created outside app.main() (tests, embedding).
        self.setWindowIcon(app_icon())
        self.resize(1000, 650)

        self._appearance_store = AppearanceStore(self._settings)
        self._appearance_store.changed.connect(self._apply_qt_theme)
        self._apply_qt_theme()
        self._shell_store = ShellPreferenceStore(self._settings)
        self._menu_order_store = ContextMenuOrderStore(self._settings)
        self._exit_store = PaneExitStore(self._settings)
        # JSON beside presets.json rather than in the ini: a binding is a list
        # of chords, and it is worth being hand-editable.
        self._keybinding_store = KeybindingStore()
        self._tabs = TerminalTabWidget(
            parent=self,
            appearance_store=self._appearance_store,
            shell_store=self._shell_store,
            exit_store=self._exit_store,
            keybinding_store=self._keybinding_store,
        )
        # Deliberately not wired to close(): the window outlives its
        # terminals. Closing the last one leaves an empty window you can open
        # a new terminal in, rather than quitting the app out from under you.
        self._minimized_bar = MinimizedBar(self._tabs)
        central = QWidget()
        column = QVBoxLayout(central)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._tabs, 1)
        column.addWidget(self._minimized_bar)
        self.setCentralWidget(central)

        self._preset_store = PresetStore()
        self._sidebar = CommandSidebar(self._preset_store, parent=self)
        self._sidebar.run_requested.connect(self._tabs.run_in_active)
        self._sidebar_dock = QDockWidget("Commands", self)
        # QMainWindow.saveState()/restoreState() key dock entries off
        # objectName - without one, saveState() warns and the dock's
        # visibility/geometry silently isn't restored.
        self._sidebar_dock.setObjectName("commandsDock")
        self._sidebar_dock.setWidget(self._sidebar)
        # Closable gives the dock an "x" (minimize) button in its title bar.
        # Closing a QDockWidget only hides it, it doesn't destroy it, and the
        # toggle action below (wired to visibilityChanged) keeps "Show
        # Sidebar" in the Commands menu in sync either way, so there's always
        # a way back.
        self._sidebar_dock.setFeatures(
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self._sidebar_dock)

        self._build_file_menu()
        self._pane_menu = PaneMenu("&Pane", self._tabs, parent=self)
        self.menuBar().addMenu(self._pane_menu)

        # Not sidebar_dock.toggleViewAction(): that built-in action's text is
        # fixed to the dock's title ("Commands"), not the friendlier "Show
        # Sidebar" we want in the menu. An independent action wired both ways
        # (toggled -> setVisible, visibilityChanged -> setChecked) keeps them
        # in sync regardless.
        sidebar_toggle_action = QAction("Show Sidebar", self)
        sidebar_toggle_action.setCheckable(True)
        sidebar_toggle_action.setChecked(True)
        sidebar_toggle_action.toggled.connect(self._sidebar_dock.setVisible)
        self._sidebar_dock.visibilityChanged.connect(sidebar_toggle_action.setChecked)
        self._macros_menu = MacrosMenu(self._preset_store, self._tabs, parent=self)
        self.menuBar().addMenu(self._macros_menu)

        self._commands_menu = CommandsMenu(
            self._preset_store,
            self._tabs,
            sidebar_toggle_action=sidebar_toggle_action,
            parent=self,
        )
        self.menuBar().addMenu(self._commands_menu)

        self._selection_menu = SelectionMenu(
            self._preset_store, self._tabs, parent=self
        )
        self.menuBar().addMenu(self._selection_menu)

        # Started here rather than in app.main() so a window built by a test
        # or an embedder gets a working scheduler too - it only ever acts on
        # its own tabs, and only fires jobs naming `instance`.
        self._cron_store = CronStore()
        self._cron_scheduler = CronScheduler(
            self._cron_store,
            self._preset_store,
            self._tabs,
            parent=self,
            instance=instance,
        )
        self._cron_scheduler.job_failed.connect(self._on_cron_job_failed)
        self._cron_scheduler.start()
        self._cron_menu = CronMenu(
            self._cron_store,
            self._preset_store,
            parent=self,
            scheduler=self._cron_scheduler,
        )
        self._cron_menu.rename_requested.connect(self.ask_rename_instance)
        self.menuBar().addMenu(self._cron_menu)
        # Permanent, so it stays on the right while transient messages (a
        # job that failed, a rename) come and go on the left.
        self._cron_status = CronStatusLabel(
            self._cron_store, self._cron_scheduler, wanted=wanted, parent=self
        )
        self.statusBar().addPermanentWidget(self._cron_status)
        if instance is None and wanted is not None:
            # Also in the title and the Cron menu; this is the one moment
            # someone is looking at the window and wondering.
            self.statusBar().showMessage(
                f"{wanted!r} is already open in another window, "
                "so no cron jobs run in this one",
                15000,
            )

        # One menu shared by every tab - it rebuilds itself on store changes,
        # so there's nothing per-tab to keep in sync.
        self._terminal_context_menu = TerminalContextMenu(
            self._preset_store,
            self._tabs,
            parent=self,
            order_store=self._menu_order_store,
        )
        self._tabs.context_menu_requested.connect(self._show_terminal_context_menu)

        self._tabs.page_menu_requested.connect(self._show_page_menu)
        # While in full screen: what to show again after it, and the pane that
        # was maximized for it.
        self._hidden_for_full_screen: list[QWidget] = []
        self._full_screen_pane: PaneWidget | None = None
        self._tabs.full_screen_toggled.connect(self.toggle_full_screen)
        self._tabs.all_tabs_closed.connect(self.leave_full_screen)

        self._build_help_menu()

        # After all dock/menu wiring so restoring dock visibility triggers
        # visibilityChanged into an already-connected sidebar_toggle_action.
        self._restore_window_state()
        # No terminal is opened here on purpose: the app starts empty and you
        # choose what to open (a shell, a specific one from File -> New
        # Terminal, or a browser tab).
        #
        # Last, and before the window is shown: adding the first web view
        # rebuilds the native window, which looks like the app closing and
        # reopening if it happens once you're already looking at it.
        prepare_window(self)

    def _show_terminal_context_menu(self, global_pos) -> None:
        self._terminal_context_menu.exec(global_pos)

    def _show_page_menu(self, menu: QMenu, global_pos: QPoint) -> None:
        """A web page's own menu, with the Pane menu added to the end."""
        menu.addSeparator()
        menu.addMenu(PaneMenu("Pane", self._tabs, menu))
        menu.popup(global_pos)

    def toggle_full_screen(self) -> None:
        """Give the active pane the whole screen, or put everything back."""
        if self.isFullScreen():
            self.leave_full_screen()
        elif self._tabs.active_pane() is not None:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowFullScreen)

    def leave_full_screen(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowFullScreen)
        self._follow_full_screen()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._follow_full_screen()

    def _follow_full_screen(self) -> None:
        """Show what suits the state the window is in.

        The desktop can change that state itself, and answers a request late,
        so this goes by the state and never by what was last asked for.
        """
        if self.isFullScreen() == self._tabs.is_full_screen:
            return
        if self.isFullScreen():
            self._show_only_the_pane()
        else:
            self._show_everything()

    def _show_only_the_pane(self) -> None:
        pane = self._tabs.active_pane()
        if pane is None:
            return
        if not pane.is_maximized and self._tabs.toggle_maximized(pane):
            self._full_screen_pane = pane
        self._hidden_for_full_screen = [
            widget
            for widget in (self.menuBar(), self.statusBar(), self._sidebar_dock)
            if not widget.isHidden()
        ]
        for widget in self._hidden_for_full_screen:
            widget.hide()
        self._tabs.set_full_screen(True)
        pane.focus_pane()

    def _show_everything(self) -> None:
        pane, self._full_screen_pane = self._full_screen_pane, None
        # Its tab may have been split or rearranged since, or it may be gone.
        if (
            pane is not None
            and self._tabs.tab_index_of(pane) != -1
            and pane.is_maximized
        ):
            self._tabs.toggle_maximized(pane)
        self._tabs.set_full_screen(False)
        for widget in self._hidden_for_full_screen:
            widget.show()
        self._hidden_for_full_screen = []

    def _apply_qt_theme(self) -> None:
        app = QApplication.instance()
        if app is not None:
            apply_qt_theme(app, self._appearance_store.current.theme)

    def _restore_window_state(self) -> None:
        geometry = self._settings.value(_GEOMETRY_KEY)
        if geometry is not None:
            self.restoreGeometry(geometry)
        dock_state = self._settings.value(_DOCK_STATE_KEY)
        if dock_state is not None:
            self.restoreState(dock_state)

    def _save_window_state(self) -> None:
        self._settings.setValue(_GEOMETRY_KEY, self.saveGeometry())
        self._settings.setValue(_DOCK_STATE_KEY, self.saveState())

    def _build_help_menu(self) -> None:
        self._help_menu = self.menuBar().addMenu("&Help")
        self._usage_action = self._help_menu.addAction("Usage")
        self._usage_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxQuestion)
        )
        self._usage_action.triggered.connect(self.show_usage)
        self._help_menu.addSeparator()
        self._about_action = self._help_menu.addAction("About qtxterm")
        self._about_action.setIcon(
            self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation)
        )
        self._about_action.triggered.connect(self.show_about)

    def show_usage(self) -> None:
        HelpDialog(self).exec()

    def show_about(self) -> None:
        AboutDialog(self).exec()

    def _build_file_menu(self) -> None:
        # QMenu.addMenu() parents the submenu in C++, but without a Python-side
        # reference kept alive too, PySide6 can garbage-collect the wrapper (and
        # the underlying object with it) - store both on self to keep them alive
        # for the window's lifetime.
        self._file_menu = self.menuBar().addMenu("&File")
        self._new_terminal_menu = self._file_menu.addMenu("New Terminal")

        default_action = self._new_terminal_menu.addAction("Default Shell")
        default_action.triggered.connect(lambda: self._tabs.new_tab())

        shells = known_shells()
        if shells:
            self._new_terminal_menu.addSeparator()
        for label, path in shells:
            action = self._new_terminal_menu.addAction(label)
            action.triggered.connect(
                lambda checked=False, p=path: self._tabs.new_tab(shell=p)
            )

        self._file_menu.addSeparator()
        browser_action = self._file_menu.addAction("New Browser")
        browser_action.triggered.connect(lambda: self._tabs.new_browser_tab())

        def show_keys() -> None:
            for action, text, shortcut in (
                (default_action, "Default Shell", shortcuts.NEW_TAB),
                (browser_action, "New Browser", shortcuts.NEW_BROWSER_TAB),
            ):
                action.setText(self._tabs.menu_text(text, shortcut))

        # Each time, because the keys can be rebound while the app is running.
        self._file_menu.aboutToShow.connect(show_keys)
        show_keys()

        self._file_menu.addSeparator()
        shortcuts_action = self._file_menu.addAction("Keyboard Shortcuts...")
        shortcuts_action.triggered.connect(self.show_keybindings)

        preferences_action = self._file_menu.addAction("Preferences...")
        preferences_action.triggered.connect(self.show_preferences)

        self._file_menu.addSeparator()
        exit_action = self._file_menu.addAction("Exit")
        exit_action.triggered.connect(self.close)

    @property
    def instance(self) -> str | None:
        return self._cron_scheduler.instance

    def ask_rename_instance(self) -> None:
        current = self.instance or self._wanted_instance or DEFAULT_INSTANCE
        name, accepted = QInputDialog.getText(
            self,
            "Rename This Window",
            "Cron jobs whose window is this name run here.\n"
            "The name lasts until this window closes.\n"
            "To start qtxterm with a name: qtxterm --name NAME",
            text=current,
        )
        if not accepted:
            return
        try:
            self.rename_instance(name)
        except InstanceNameError as exc:
            QMessageBox.warning(self, "Rename This Window", str(exc))

    def rename_instance(self, name: str) -> None:
        """Run cron jobs for `name` from now on, or raise and change nothing.

        The new name is locked before the old one is let go, so a refused
        rename leaves this window exactly as it was - never between names.
        Jobs naming the old name stay with it and wait for a window that
        takes it; they do not follow the rename.
        """
        name = validate_instance_name(name)
        old = self.instance
        if old is not None and same_instance(name, old):
            # Same lock file (names ignore case), so only the spelling changes.
            lock = self._instance_lock
        else:
            lock = claim_instance(name, self._lock_dir)
            if lock is None:
                raise InstanceNameError(
                    f"{name!r} is already open in another window. "
                    "Close that one first, or pick another name."
                )
            if self._instance_lock is not None:
                self._instance_lock.unlock()
        self._instance_lock = lock
        self._wanted_instance = name
        self._cron_scheduler.instance = name
        self.setWindowTitle(window_title(name, name))
        self._cron_menu.reload()
        self._cron_status.wanted = name
        self._cron_status.refresh()

        message = f"This window now runs cron jobs for {name!r}"
        if old is not None and not same_instance(name, old):
            waiting = sum(
                1
                for job in self._cron_store.jobs
                if same_instance(job.instance or DEFAULT_INSTANCE, old)
            )
            if waiting:
                message += (
                    f". {waiting} job(s) for {old!r} will wait for a window "
                    "with that name"
                )
        self.statusBar().showMessage(message, 15000)

    def _on_cron_job_failed(self, name: str, reason: str) -> None:
        """Say it in the status bar rather than a dialog.

        A job fires on a schedule, so a modal would appear over whatever you
        were doing, possibly while you were away - and possibly once a minute.
        """
        self.statusBar().showMessage(f"Cron job {name!r}: {reason}", 10000)

    def show_keybindings(self) -> None:
        KeybindingsDialog(self._keybinding_store, self).exec()

    def show_preferences(self) -> None:
        PreferencesDialog(
            self._appearance_store,
            self,
            shell_store=self._shell_store,
            order_store=self._menu_order_store,
            exit_store=self._exit_store,
        ).exec()

    def closeEvent(self, event) -> None:
        # Or the next window would open in it, without its menus and sidebar.
        self.leave_full_screen()
        self._save_window_state()
        self._tabs.close_all_tabs()
        super().closeEvent(event)
