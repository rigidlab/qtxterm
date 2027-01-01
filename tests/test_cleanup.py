"""Nothing is left behind when panes close, and nothing is lost when they move.

A pane owns things Python will not tidy up by itself: a shell process, the
terminal device it is attached to, a thread reading from it, and a web page
with a Chromium process behind it. A move takes a pane out of one tab and
puts it in another, which is one step away from closing it - so each case
here checks both sides: what is gone has let go of everything, and what is
still open has lost nothing.

tests/test_soak.py asks the same over hours, where a leak shows as drift.
These say which action caused it.
"""

from __future__ import annotations

import gc
import os
import signal
import socket
import sys
import weakref
from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QMenu, QSplitter

from conftest import FakePtySession
from qtxterm import browser_widget, terminal_widget
from qtxterm.browser_widget import BrowserWidget
from qtxterm.exit_prefs import CLOSE_CLEAN, PaneExitStore
from qtxterm.main_window import MainWindow
from qtxterm.pane import PaneWidget
from qtxterm.terminal_tabs import PANE_BROWSER, TerminalTabWidget
from qtxterm.terminal_widget import TerminalWidget

SIDE_BY_SIDE = Qt.Orientation.Horizontal
STACKED = Qt.Orientation.Vertical

posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="looks at POSIX processes and terminals"
)


def settle(qtbot) -> None:
    """Let deferred deletes and zero-delay timers happen."""
    for _ in range(3):
        qtbot.wait(20)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()


class Watched:
    """A tab widget, and every pane that was ever in it."""

    def __init__(self, tabs: TerminalTabWidget, qtbot) -> None:
        self.tabs = tabs
        self.qtbot = qtbot
        self.sessions: dict[str, FakePtySession] = {}
        self.pages: dict[str, object] = {}
        self.wrappers: dict[str, weakref.ref] = {}
        self._before = {id(w) for w in QApplication.allWidgets()}

    def _remember(self, name: str, pane: PaneWidget) -> PaneWidget:
        pane.rename(name)
        self.pages[name] = pane._view.page()
        self.wrappers[name] = weakref.ref(pane)
        return pane

    def tab(self, name: str) -> TerminalWidget:
        self.sessions[name] = FakePtySession()
        pane = self.tabs.new_tab(shell="/bin/bash", pty_session=self.sessions[name])
        return self._remember(name, pane)

    def split(self, name: str, orientation=SIDE_BY_SIDE) -> TerminalWidget:
        self.sessions[name] = FakePtySession()
        pane = self.tabs.split_active(
            orientation, shell="/bin/bash", pty_session=self.sessions[name]
        )
        return self._remember(name, pane)

    def browser_tab(self, name: str) -> BrowserWidget:
        return self._remember(name, self.tabs.new_browser_tab(url="about:blank"))

    def browser_split(self, name: str) -> BrowserWidget:
        pane = self.tabs.split_active(kind=PANE_BROWSER, url="about:blank")
        return self._remember(name, pane)

    def layout(self) -> list[list[str]]:
        tabs = self.tabs
        return [
            [pane.custom_name for pane in tabs._panes_in(tabs.widget(i))]
            for i in range(tabs.count())
        ]

    def check(self, expected: list[list[str]]) -> None:
        """The layout is `expected`, and everything not in it is gone."""
        settle(self.qtbot)
        tabs = self.tabs
        assert self.layout() == expected
        still_open = {name for tab in expected for name in tab}

        for name, session in self.sessions.items():
            assert session.closed is (name not in still_open), f"shell of {name}"
        for name, page in self.pages.items():
            alive = shiboken6.isValid(page)
            assert alive is (name in still_open), f"web page of {name}"
        for name, wrapper in self.wrappers.items():
            # A pane kept alive by a stray reference keeps its shell's
            # terminal device open with it.
            alive = wrapper() is not None
            assert alive is (name in still_open), f"Python object of {name}"

        roots = [tabs.widget(i) for i in range(tabs.count())]
        reachable = {id(root) for root in roots}
        for root in roots:
            reachable |= {id(s) for s in root.findChildren(QSplitter)}
            reachable |= {id(pane) for pane in tabs._panes_in(root)}
        stray = [
            widget
            for widget in QApplication.allWidgets()
            if isinstance(widget, (PaneWidget, QSplitter))
            and id(widget) not in reachable | self._before
        ]
        assert stray == [], "still alive, but in no tab"
        for splitter in {s for r in roots for s in r.findChildren(QSplitter)}:
            assert splitter.count() > 1, "a splitter around a single pane"

        for records in (tabs._auto_titles, tabs._custom_titles, tabs._focused_panes):
            assert set(records) <= set(roots), "a record for a tab that is gone"
        for root, pane in tabs._focused_panes.items():
            assert pane in tabs._panes_in(root), "remembers a pane that left"

        assert not tabs._pane_drag.is_active
        assert not tabs._pane_drag._escape.isEnabled()
        assert QApplication.overrideCursor() is None


@pytest.fixture
def tabs(qtbot, monkeypatch, tmp_path):
    monkeypatch.setattr(terminal_widget, "create_pty_session", FakePtySession)
    settings = QSettings(str(tmp_path / "exit.ini"), QSettings.Format.IniFormat)
    exit_store = PaneExitStore(settings)
    exit_store.save(CLOSE_CLEAN)
    widget = TerminalTabWidget(exit_store=exit_store)
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    widget.show()
    qtbot.waitExposed(widget)
    yield widget
    widget._pane_drag.cancel()
    widget.close_all_tabs()


@pytest.fixture
def watched(tabs, qtbot) -> Watched:
    return Watched(tabs, qtbot)


def mouse(pane, kind, pos: QPoint) -> None:
    button = Qt.MouseButton.LeftButton
    QApplication.sendEvent(
        pane,
        QMouseEvent(
            kind,
            QPointF(pos),
            QPointF(pane.mapToGlobal(pos)),
            button,
            button,
            Qt.KeyboardModifier.NoModifier,
        ),
    )


def start_drag(pane) -> None:
    grip = pane._strip_rect().center().toPoint()
    mouse(pane, QEvent.Type.MouseButtonPress, grip)
    mouse(pane, QEvent.Type.MouseMove, grip - QPoint(0, 100))


# -- moving -----------------------------------------------------------------


def test_moving_the_only_pane_of_a_tab(tabs, watched) -> None:
    """The tab goes; its pane, shell and page carry on in the other one."""
    watched.tab("stays")
    moved = watched.tab("moved")
    tabs.rename_tab(1, "work")

    tabs.move_pane_to_tab(moved, tabs.widget(0))
    del moved
    watched.check([["stays", "moved"]])

    tabs.close_tab_at(0)
    watched.check([])


def test_moving_the_only_pane_of_a_tab_with_a_web_page(tabs, watched) -> None:
    watched.tab("shell")
    moved = watched.browser_tab("page")

    tabs.move_pane_to_tab(moved, tabs.widget(0))
    watched.check([["shell", "page"]])

    tabs.close_pane(moved)
    del moved
    watched.check([["shell"]])


def test_emptying_a_nested_split_one_pane_at_a_time(tabs, watched) -> None:
    watched.tab("target")
    watched.tab("a")
    watched.split("b")
    watched.split("c", STACKED)
    watched.browser_split("d")
    target = tabs.widget(0)

    for left in (["a", "b", "c"], ["a", "b"], ["a"], []):
        leaving = tabs._panes_in(tabs.widget(1))[-1]
        tabs.move_pane_to_tab(leaving, target)
        del leaving
        target = tabs.widget(0)
        settle(watched.qtbot)
        assert [sorted(tab) for tab in watched.layout()[1:]] == ([left] if left else [])

    assert sorted(watched.layout()[0]) == ["a", "b", "c", "d", "target"]
    watched.check(watched.layout())
    tabs.close_tab_at(0)
    watched.check([])


def test_moving_back_and_forth_leaves_nothing_behind(tabs, watched) -> None:
    watched.tab("a")
    moved = watched.split("b")

    for _ in range(10):
        tabs.move_pane_to_new_tab(moved)
        tabs.move_pane_to_tab(moved, tabs.widget(0))
    watched.check([["a", "b"]])

    for _ in range(10):
        tabs.move_active_pane(-1, 0)
        tabs.move_active_pane(1, 0)
    watched.check([["a", "b"]])


# -- closing ----------------------------------------------------------------


def test_closing_a_tab_of_nested_splits(tabs, watched) -> None:
    watched.tab("other")
    watched.tab("a")
    watched.split("b")
    watched.split("c", STACKED)
    watched.browser_split("d")

    tabs.close_tab_at(1)

    watched.check([["other"]])


def test_clicking_the_x_twice_closes_one_pane(tabs, watched) -> None:
    watched.tab("a")
    watched.split("b")
    closing = watched.split("c")

    closing.close_requested.emit()
    closing.close_requested.emit()
    del closing

    watched.check([["a", "b"]])


def test_closing_a_pane_in_the_moment_its_shell_exits(tabs, watched) -> None:
    """Both want the pane closed, and one is waiting its turn."""
    watched.tab("a")
    closing = watched.split("b")

    closing.process_exited.emit(0)
    tabs.close_pane(closing)
    del closing

    watched.check([["a"]])


def test_a_shell_that_exits_after_its_pane_moved(tabs, watched) -> None:
    watched.tab("a")
    moved = watched.tab("b")
    tabs.move_pane_to_tab(moved, tabs.widget(0))
    tabs.move_pane_to_new_tab(moved)

    moved.process_exited.emit(0)
    del moved

    watched.check([["a"]])


def test_a_pane_closed_while_loading_never_starts_its_shell(tabs, watched) -> None:
    """The page reports in a moment later, and would start a shell that no
    pane is left to close."""
    pane = watched.tab("a")
    pane.shutdown()

    pane._bridge.ready(80, 24)

    assert watched.sessions["a"].start_calls == []


def test_a_page_waiting_for_its_server_stops_when_closed(
    tabs, watched, monkeypatch
) -> None:
    monkeypatch.setattr(browser_widget, "RETRY_INTERVAL_MS", 50)
    watched.tab("a")
    # Bound but not listening: the port is ours, and connecting is refused.
    refusing = socket.socket()
    refusing.bind(("127.0.0.1", 0))
    port = refusing.getsockname()[1]
    pane = tabs.split_active(kind=PANE_BROWSER, url=f"127.0.0.1:{port}")
    watched._remember("page", pane)
    pane.wait_for_server()
    timer = pane._retry_timer
    watched.qtbot.waitUntil(timer.isActive, timeout=10000)
    tabs.move_pane_to_new_tab(pane)

    tabs.close_pane(pane)
    assert not timer.isActive()

    refusing.close()
    del pane, timer
    watched.check([["a"]])


# -- minimized, maximized and arranged -------------------------------------


def test_minimized_panes_keep_everything_and_close_like_any_other(
    tabs, watched
) -> None:
    watched.tab("a")
    minimized = watched.split("b")
    watched.browser_split("page")
    tabs.minimize_pane()
    tabs.minimize_pane(minimized)
    watched.check([["a", "b", "page"]])

    # Its shell exits while it is out of sight.
    minimized.process_exited.emit(0)
    del minimized
    watched.check([["a", "page"]])

    tabs.close_tab_at(0)
    watched.check([])


@pytest.mark.parametrize("state", ["minimized", "maximized", "plain"])
def test_arranging_replaces_the_splitters_and_nothing_else(
    tabs, watched, state
) -> None:
    for name in ("a", "b", "c", "d", "e"):
        watched.tab(name) if name == "a" else watched.split(name)
    if state == "minimized":
        tabs.minimize_pane()
    elif state == "maximized":
        tabs.toggle_maximized()

    for _ in range(12):
        tabs.next_layout()
        settle(watched.qtbot)
        assert sorted(watched.layout()[0]) == ["a", "b", "c", "d", "e"]
    watched.check(watched.layout())

    tabs.close_tab_at(0)
    watched.check([])


def test_minimizing_a_lone_pane_leaves_no_splitters(tabs, watched) -> None:
    watched.tab("a")
    for _ in range(3):
        tabs.minimize_pane()
        settle(watched.qtbot)
        assert watched.layout() == [["a"]]
        tabs.restore_pane()
    watched.check([["a"]])
    tabs.minimize_pane()
    tabs.close_tab_at(0)
    watched.check([])


@pytest.mark.parametrize("end", ["undo", "close tab", "move all away"])
def test_a_layout_lets_go_of_panes_that_leave(tabs, watched, end) -> None:
    """It remembers how the panes were before, but not ones since closed."""
    first = watched.tab("a")
    watched.split("b")
    watched.browser_split("page")
    tabs.set_layout("grid")
    tabs.close_pane(first)
    del first
    watched.check([["b", "page"]])

    if end == "undo":
        tabs.set_layout(None)
        watched.check([["b", "page"]])
        tabs.close_tab_at(0)
    elif end == "move all away":
        tabs.move_pane_to_new_tab(tabs.active_pane())
        tabs.move_active_pane_to_slot(0)
        watched.check(watched.layout())
        tabs.close_tab_at(0)
    else:
        tabs.close_tab_at(0)
    watched.check([])
    assert not tabs._layouts


# -- in the middle of a drag ------------------------------------------------


@pytest.mark.parametrize(
    "how", ["new tab", "other tab", "swap", "minimize", "arrange", "close", "close tab"]
)
def test_a_drag_interrupted_from_the_keyboard(tabs, watched, how) -> None:
    """The pane goes from under the pointer, so no release ever arrives to
    put the cursor and the Escape key back."""
    watched.tab("other")
    watched.tab("a")
    dragged = watched.split("b")
    start_drag(dragged)
    assert tabs._pane_drag.is_active

    if how == "new tab":
        tabs.move_pane_to_new_tab(dragged)
        expected = [["other"], ["a"], ["b"]]
    elif how == "other tab":
        tabs.move_active_pane_to_slot(0)
        expected = [["other", "b"], ["a"]]
    elif how == "swap":
        tabs.move_active_pane(-1, 0)
        expected = [["other"], ["b", "a"]]
    elif how == "minimize":
        tabs.minimize_pane()
        expected = [["other"], ["a", "b"]]
    elif how == "arrange":
        tabs.set_layout("rows")
        expected = [["other"], ["a", "b"]]
    elif how == "close":
        tabs.close_active_pane()
        expected = [["other"], ["a"]]
    else:
        tabs.close_tab_at(1)
        expected = [["other"]]
    del dragged

    watched.check(expected)


# -- the window -------------------------------------------------------------


def test_a_dismissed_page_menu_is_deleted(qtbot, tmp_path: Path) -> None:
    """A fresh menu each time, holding a Pane menu that listens to the tabs."""
    settings = QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings=settings)
    qtbot.addWidget(window)
    window.show()
    browser = window._tabs.new_browser_tab(url="about:blank")

    def menus() -> int:
        return sum(isinstance(w, QMenu) for w in QApplication.allWidgets())

    settle(qtbot)
    before = menus()
    for _ in range(3):
        # Not the page's own menu: Chromium only makes one for a real click.
        menu = QMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        browser.page_menu_requested.emit(menu, QPoint(10, 10))
        menu.close()
        del menu
    settle(qtbot)

    assert menus() == before
    window.close()


# -- real shells ------------------------------------------------------------


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def open_terminal_devices() -> int:
    """How many terminals this process holds the controlling end of."""
    count = 0
    for fd in os.listdir("/proc/self/fd"):
        try:
            count += "ptmx" in os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue  # Listing the folder used one, which is closed by now.
    return count


@pytest.fixture
def real_tabs(qtbot):
    widget = TerminalTabWidget()
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    widget.show()
    qtbot.waitExposed(widget)
    yield widget
    widget.close_all_tabs()


def started(qtbot, pane) -> int:
    """Wait for the pane's shell, and return its process id."""
    qtbot.waitUntil(lambda: pane.is_pty_started, timeout=15000)
    return pane._pty._process.pid


@posix_only
def test_a_moved_shell_is_the_same_process_until_closed(real_tabs, qtbot) -> None:
    tabs = real_tabs
    first = tabs.new_tab(shell="/bin/sh")
    moved = tabs.new_tab(shell="/bin/sh")
    first_pid, moved_pid = started(qtbot, first), started(qtbot, moved)
    reader = moved._pty._reader_thread

    tabs.move_pane_to_tab(moved, tabs.widget(0))
    tabs.move_pane_to_new_tab(moved)
    tabs.move_pane_to_tab(moved, tabs.widget(0))
    settle(qtbot)
    assert tabs.count() == 1
    assert moved._pty._process.pid == moved_pid
    assert moved._pty.is_alive and reader.is_alive()

    # And still wired up, both ways.
    heard: list[str] = []
    moved._pty.output_ready.connect(heard.append)
    moved.send_command("echo $((40 + 2))")
    qtbot.waitUntil(lambda: "42" in "".join(heard), timeout=5000)

    tabs.close_pane(moved)
    assert not is_running(moved_pid)
    assert not reader.is_alive()
    assert is_running(first_pid)


@posix_only
def test_closing_a_pane_stops_what_was_running_in_it(real_tabs, qtbot) -> None:
    """A dev server left behind would hold its port with no window to stop it."""
    tabs = real_tabs
    pane = tabs.new_tab(shell="/bin/sh")
    started(qtbot, pane)
    heard: list[str] = []
    pane._pty.output_ready.connect(heard.append)
    pane.send_command("sh -c 'echo pid=$$=; exec sleep 300'")

    def server_pid() -> int | None:
        parts = "".join(heard).split("pid=")
        found = [p.split("=")[0] for p in parts[1:] if p.split("=")[0].isdigit()]
        return int(found[-1]) if found else None

    qtbot.waitUntil(lambda: server_pid() is not None, timeout=5000)
    pid = server_pid()
    try:
        assert is_running(pid)
        tabs.move_pane_to_new_tab(pane)
        tabs.close_pane(pane)
        qtbot.waitUntil(lambda: not is_running(pid), timeout=3000)
    finally:
        if is_running(pid):
            os.kill(pid, signal.SIGKILL)


@pytest.mark.skipif(sys.platform != "linux", reason="counts them in /proc")
@pytest.mark.parametrize("how", ["closed", "exited"])
def test_the_terminal_device_is_given_back(real_tabs, qtbot, how) -> None:
    """There are only so many, and running out stops every new terminal."""
    tabs = real_tabs
    gc.collect()
    before = open_terminal_devices()
    kept = [tabs.new_tab(shell="/bin/sh"), tabs.new_tab(shell="/bin/sh")]
    for pane in kept:
        started(qtbot, pane)
    assert open_terminal_devices() == before + 2
    tabs.move_pane_to_tab(kept[1], tabs.widget(0))

    if how == "exited":
        for pane in kept:
            with qtbot.waitSignal(pane.process_exited, timeout=5000):
                pane.send_command("exit")
    while tabs.count():
        tabs.close_tab_at(0)

    # With the panes still referred to, as cron does with the last one each
    # job used: closing must not wait for Python to forget them.
    assert open_terminal_devices() == before


@posix_only
def test_a_failed_shell_keeps_its_pane_and_a_clean_one_does_not(
    qtbot, tmp_path: Path
) -> None:
    """What it printed on the way out is the only clue to what went wrong."""
    settings = QSettings(str(tmp_path / "exit.ini"), QSettings.Format.IniFormat)
    exit_store = PaneExitStore(settings)
    exit_store.save(CLOSE_CLEAN)
    tabs = TerminalTabWidget(exit_store=exit_store)
    qtbot.addWidget(tabs)
    tabs.show()
    failed, clean = tabs.new_tab(shell="/bin/sh"), tabs.new_tab(shell="/bin/sh")
    try:
        for pane, code in ((failed, 3), (clean, 0)):
            started(qtbot, pane)
            with qtbot.waitSignal(pane.process_exited, timeout=5000) as exited:
                pane.send_command(f"exit {code}")
            assert exited.args == [code]

        # The failed one went first, so by now it would have closed as well.
        qtbot.waitUntil(lambda: tabs.tab_index_of(clean) == -1, timeout=5000)
        assert tabs.tab_index_of(failed) == 0
        assert tabs.count() == 1
    finally:
        tabs.close_all_tabs()


@posix_only
def test_closing_the_window_ends_every_shell(qtbot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "window.ini"), QSettings.Format.IniFormat)
    window = MainWindow(settings=settings)
    qtbot.addWidget(window)
    window.show()
    tabs = window._tabs
    panes = [tabs.new_tab(shell="/bin/sh"), tabs.split_active(shell="/bin/sh")]
    panes.append(tabs.new_tab(shell="/bin/sh"))
    pids = []
    for index, pane in ((0, panes[0]), (0, panes[1]), (1, panes[2])):
        tabs.setCurrentIndex(index)
        pids.append(started(qtbot, pane))
    tabs.move_pane_to_tab(panes[2], tabs.widget(0))

    window.close()

    assert [pid for pid in pids if is_running(pid)] == []
