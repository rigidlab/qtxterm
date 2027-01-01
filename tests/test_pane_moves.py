"""Moving panes: by dragging the name strip, by direction, and between tabs."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QContextMenuEvent, QKeySequence, QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import FakePtySession
from qtxterm import browser_widget, shortcuts
from qtxterm.browser_widget import BrowserWidget
from qtxterm.keybindings import KeybindingStore
from qtxterm.pane_drag import DOWN, LEFT, RIGHT, UP, drop_side, side_rect
from qtxterm.pane_menu import PaneMenu
from qtxterm.terminal_tabs import PANE_BROWSER, TerminalTabWidget

SIDE_BY_SIDE = Qt.Orientation.Horizontal
STACKED = Qt.Orientation.Vertical
PRESS = QEvent.Type.MouseButtonPress
MOVE = QEvent.Type.MouseMove
RELEASE = QEvent.Type.MouseButtonRelease


@pytest.fixture
def tabs(qtbot):
    widget = TerminalTabWidget()
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    widget.show()
    qtbot.waitExposed(widget)
    yield widget
    # Never leave the override cursor or event filter to the next test.
    widget._pane_drag.cancel()


def terminal(tabs, name="bash"):
    return tabs.new_tab(shell=f"/bin/{name}", pty_session=FakePtySession())


def split(tabs, qtbot, orientation=SIDE_BY_SIDE, name="zsh"):
    pane = tabs.split_active(
        orientation, shell=f"/bin/{name}", pty_session=FakePtySession()
    )
    qtbot.wait(20)
    return pane


def panes(tabs, index=0):
    return tabs._panes_in(tabs.widget(index))


def mouse(pane, kind, pos: QPoint, button=Qt.MouseButton.LeftButton) -> None:
    """Deliver a mouse event to `pane`, at `pos` in its own coordinates."""
    held = Qt.MouseButton.NoButton if kind == RELEASE else button
    QApplication.sendEvent(
        pane,
        QMouseEvent(
            kind,
            QPointF(pos),
            QPointF(pane.mapToGlobal(pos)),
            Qt.MouseButton.NoButton if kind == MOVE else button,
            held,
            Qt.KeyboardModifier.NoModifier,
        ),
    )


def grab(pane) -> None:
    mouse(pane, PRESS, pane._strip_rect().center().toPoint())


def drag(tabs, pane, to: QPoint) -> None:
    """Drag `pane` by its name to `to`, in the tab widget's coordinates."""
    grab(pane)
    mouse(pane, MOVE, pane.mapFrom(tabs, to))
    mouse(pane, RELEASE, pane.mapFrom(tabs, to))


def point_in(tabs, pane, x: float, y: float) -> QPoint:
    rect = tabs.pane_rect(pane)
    return QPoint(
        rect.left() + int(rect.width() * x), rect.top() + int(rect.height() * y)
    )


def test_drop_side_is_the_nearest_edge_and_nothing_in_the_middle() -> None:
    rect = QRect(100, 100, 200, 100)
    assert drop_side(rect, QPoint(110, 150)) == LEFT
    assert drop_side(rect, QPoint(290, 150)) == RIGHT
    assert drop_side(rect, QPoint(200, 105)) == UP
    assert drop_side(rect, QPoint(200, 195)) == DOWN
    assert drop_side(rect, QPoint(200, 150)) is None


def test_the_highlight_covers_the_half_the_pane_will_take() -> None:
    rect = QRect(100, 100, 200, 100)
    assert side_rect(rect, LEFT) == QRect(100, 100, 100, 100)
    assert side_rect(rect, RIGHT) == QRect(200, 100, 100, 100)
    assert side_rect(rect, UP) == QRect(100, 100, 200, 50)
    assert side_rect(rect, DOWN) == QRect(100, 150, 200, 50)
    assert side_rect(rect, None) == rect


@pytest.mark.parametrize(
    ("x", "y", "orientation", "first"),
    [
        (0.05, 0.5, SIDE_BY_SIDE, "dragged"),
        (0.95, 0.5, SIDE_BY_SIDE, "target"),
        (0.5, 0.05, STACKED, "dragged"),
        (0.5, 0.95, STACKED, "target"),
    ],
)
def test_dropping_on_an_edge_puts_the_pane_on_that_side(
    tabs, qtbot, x, y, orientation, first
) -> None:
    target = terminal(tabs)
    dragged = split(tabs, qtbot)

    drag(tabs, dragged, point_in(tabs, target, x, y))

    expected = [dragged, target] if first == "dragged" else [target, dragged]
    assert panes(tabs) == expected
    assert tabs.widget(0).orientation() is orientation
    assert tabs.active_pane() is dragged
    assert tabs.tabText(0) == "0:bash"  # rearranging does not rename the tab
    qtbot.wait(20)
    assert all(pane.isVisible() and pane.width() > 100 for pane in expected)


def test_dropping_in_the_middle_swaps(tabs, qtbot) -> None:
    first = terminal(tabs)
    second = split(tabs, qtbot)
    third = split(tabs, qtbot, STACKED, "fish")

    # Across splits: first is beside the stack that third is in.
    drag(tabs, first, point_in(tabs, third, 0.5, 0.5))

    assert panes(tabs) == [third, second, first]
    assert tabs.active_pane() is first


def test_dropping_on_another_tab_joins_it(tabs, qtbot) -> None:
    other = terminal(tabs)
    stays = terminal(tabs)
    dragged = split(tabs, qtbot)
    rect = tabs.tabBar().tabRect(0)

    drag(tabs, dragged, tabs.tabBar().mapTo(tabs, rect.center()))

    assert panes(tabs, 0) == [other, dragged]
    assert panes(tabs, 1) == [stays]
    assert tabs.currentIndex() == 0
    assert tabs.active_pane() is dragged


def test_dropping_beside_the_tabs_makes_a_new_one(tabs, qtbot) -> None:
    stays = terminal(tabs)
    dragged = split(tabs, qtbot)

    drag(tabs, dragged, QPoint(tabs.tabBar().geometry().right() + 60, 8))

    assert [tabs.widget(0), tabs.widget(1)] == [stays, dragged]


def test_a_drag_shows_where_the_pane_would_land(tabs, qtbot) -> None:
    target = terminal(tabs)
    dragged = split(tabs, qtbot)
    overlay = tabs._pane_drag._overlay

    grab(dragged)
    mouse(dragged, MOVE, dragged.mapFrom(tabs, point_in(tabs, target, 0.05, 0.5)))
    assert overlay.isVisible()
    assert overlay.geometry() == side_rect(tabs.pane_rect(target), LEFT)

    # Over itself there is nowhere to go.
    mouse(dragged, MOVE, dragged.rect().center())
    assert overlay.isVisible() is False
    mouse(dragged, RELEASE, dragged.rect().center())
    assert panes(tabs) == [target, dragged]
    assert QApplication.overrideCursor() is None


def test_escape_calls_a_drag_off(tabs, qtbot) -> None:
    target = terminal(tabs)
    dragged = split(tabs, qtbot)
    there = dragged.mapFrom(tabs, point_in(tabs, target, 0.05, 0.5))

    grab(dragged)
    mouse(dragged, MOVE, there)
    # Real key routing, so this fails if a focused web view gets it first.
    qtbot.keyClick(tabs.window().windowHandle(), Qt.Key.Key_Escape)
    mouse(dragged, MOVE, there)
    mouse(dragged, RELEASE, there)

    assert panes(tabs) == [target, dragged]
    assert tabs._pane_drag._overlay.isVisible() is False
    assert QApplication.overrideCursor() is None


def test_escape_is_left_to_the_shell_except_during_a_drag(tabs, qtbot) -> None:
    target = terminal(tabs)
    dragged = split(tabs, qtbot)
    escape = tabs._pane_drag._escape
    assert escape.isEnabled() is False

    drag(tabs, dragged, point_in(tabs, target, 0.5, 0.5))

    assert escape.isEnabled() is False


def test_dragging_across_a_web_page(tabs, qtbot) -> None:
    """With events running: watching them all for Escape crashed here."""
    terminal(tabs)
    browser = tabs.split_active(kind=PANE_BROWSER, url="about:blank")
    dragged = split(tabs, qtbot, STACKED)
    grab(dragged)
    for y in (0.1, 0.5, 0.9):
        mouse(dragged, MOVE, dragged.mapFrom(tabs, point_in(tabs, browser, 0.5, y)))
        qtbot.wait(100)
    mouse(dragged, RELEASE, dragged.mapFrom(tabs, point_in(tabs, browser, 0.5, 0.05)))
    qtbot.wait(100)

    assert panes(tabs)[1:] == [dragged, browser]


def test_a_dragged_pane_can_close_under_the_pointer(tabs, qtbot) -> None:
    """Its shell may exit at any moment."""
    target = terminal(tabs)
    dragged = split(tabs, qtbot)
    grab(dragged)
    mouse(dragged, MOVE, dragged.mapFrom(tabs, point_in(tabs, target, 0.05, 0.5)))

    tabs.close_pane(dragged)

    assert tabs._pane_drag.is_active is False
    assert tabs._pane_drag._overlay.isVisible() is False
    assert QApplication.overrideCursor() is None


def test_a_click_on_the_name_only_activates_the_pane(tabs, qtbot) -> None:
    first = terminal(tabs)
    second = split(tabs, qtbot)
    assert tabs.active_pane() is second

    centre = first._strip_rect().center().toPoint()
    mouse(first, PRESS, centre)
    mouse(first, MOVE, centre + QPoint(2, 1))
    mouse(first, RELEASE, centre + QPoint(2, 1))

    assert tabs.active_pane() is first
    assert panes(tabs) == [first, second]


def test_moving_by_direction_crosses_splits_and_keeps_sizes(tabs, qtbot) -> None:
    left = terminal(tabs)
    top = split(tabs, qtbot)
    bottom = split(tabs, qtbot, STACKED, "fish")
    tabs.widget(0).setSizes([600, 300])
    sizes = tabs.widget(0).sizes()

    assert tabs.active_pane() is bottom
    assert tabs.move_active_pane(-1, 0) is True

    assert panes(tabs) == [bottom, top, left]
    assert tabs.widget(0).sizes() == sizes
    assert tabs.active_pane() is bottom
    assert [pane.pane_label for pane in panes(tabs)] == ["a:fish", "b:zsh", "c:bash"]
    # Already at the edge.
    assert tabs.move_active_pane(-1, 0) is False


def test_a_lone_browser_tab_can_join_a_terminal(tabs, qtbot) -> None:
    shell = terminal(tabs)
    browser = tabs.new_browser_tab(url="about:blank")
    assert tabs.count() == 2

    assert tabs.move_pane_to_tab(browser, tabs.widget(0)) is True

    assert tabs.count() == 1
    assert panes(tabs) == [shell, browser]
    assert tabs.active_pane() is browser
    assert set(tabs._auto_titles) == {tabs.widget(0)}


def press(tabs, qtbot, action, spelling: int = 0) -> None:
    """Press the keys bound to `action`, as the window would receive them."""
    chord = QKeySequence(shortcuts.sequences_for(action)[spelling])[0]
    window = tabs.window().windowHandle()
    qtbot.keyClick(window, chord.key(), chord.keyboardModifiers())


def test_the_keyboard_moves_a_pane_between_tabs(tabs, qtbot) -> None:
    first = terminal(tabs)
    moved = split(tabs, qtbot)
    second, third = terminal(tabs), terminal(tabs)
    tabs.setCurrentIndex(0)
    tabs.activate_pane(moved)

    press(tabs, qtbot, shortcuts.MOVE_PANE_NEXT_TAB)
    assert [panes(tabs, i) for i in range(3)] == [[first], [second, moved], [third]]
    assert tabs.currentIndex() == 1
    assert tabs.active_pane() is moved

    # Again carries it on, and the ends wrap both ways.
    press(tabs, qtbot, shortcuts.MOVE_PANE_NEXT_TAB)
    assert panes(tabs, 2) == [third, moved]
    press(tabs, qtbot, shortcuts.MOVE_PANE_NEXT_TAB)
    assert panes(tabs, 0) == [first, moved]
    press(tabs, qtbot, shortcuts.MOVE_PANE_PREV_TAB)
    assert [panes(tabs, i) for i in range(3)] == [[first], [second], [third, moved]]
    assert tabs.active_pane() is moved


@pytest.mark.parametrize(
    "action", [shortcuts.MOVE_PANE_NEXT_TAB, shortcuts.MOVE_PANE_PREV_TAB]
)
def test_the_keyboard_joins_a_lone_pane_to_another_tab(tabs, qtbot, action) -> None:
    shell, moved = terminal(tabs), terminal(tabs)

    press(tabs, qtbot, action)

    assert tabs.count() == 1
    assert panes(tabs) == [shell, moved]
    assert tabs.active_pane() is moved


def test_the_keyboard_pulls_a_pane_into_a_new_tab(tabs, qtbot) -> None:
    first = terminal(tabs)
    moved = split(tabs, qtbot)

    press(tabs, qtbot, shortcuts.MOVE_PANE_NEW_TAB)
    assert [panes(tabs, i) for i in range(tabs.count())] == [[first], [moved]]
    assert tabs.active_pane() is moved

    # Already on its own, so there is nothing left to do.
    press(tabs, qtbot, shortcuts.MOVE_PANE_NEW_TAB)
    assert [panes(tabs, i) for i in range(tabs.count())] == [[first], [moved]]


def test_with_one_tab_there_is_nowhere_to_move_a_pane(tabs, qtbot) -> None:
    before = [terminal(tabs), split(tabs, qtbot)]

    press(tabs, qtbot, shortcuts.MOVE_PANE_NEXT_TAB)

    assert tabs.count() == 1
    assert panes(tabs) == before


def test_moving_a_pane_keeps_a_renamed_tabs_name(tabs, qtbot) -> None:
    target = terminal(tabs)
    dragged = split(tabs, qtbot)
    tabs.rename_tab(0, "work")

    tabs.move_pane_beside(dragged, target, STACKED, before=True)

    assert tabs.tabText(0) == "0:work"


def name(action) -> str:
    """A menu entry without the keys shown beside it."""
    return action.text().split("\t")[0]


def test_the_keyboard_opens_a_browser_tab(tabs, qtbot, monkeypatch) -> None:
    monkeypatch.setattr(browser_widget, "HOME_URL", "about:blank")
    terminal(tabs)

    press(tabs, qtbot, shortcuts.NEW_BROWSER_TAB)

    assert tabs.count() == 2
    assert isinstance(tabs.active_pane(), BrowserWidget)


def test_the_menu_shows_the_keys_in_force(qtbot, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(shortcuts, "IS_MAC", False)
    store = KeybindingStore(tmp_path / "keybindings.json")
    tabs = TerminalTabWidget(keybinding_store=store)
    qtbot.addWidget(tabs)
    for _ in range(4):
        terminal(tabs)
    tabs.setCurrentIndex(1)
    menu = PaneMenu("Pane", tabs)
    qtbot.addWidget(menu)

    def shown(of) -> dict[str, str]:
        of_menu = [a.text().partition("\t") for a in of.actions()]
        return {text: keys for text, _tab, keys in of_menu if text}

    assert shown(menu)["Close"] == "Alt+Shift+W"
    assert shown(menu)["Move to New Tab"] == "Alt+Shift+T"
    assert shown(menu._tab_menu) == {
        "0:bash": "Alt+Shift+0",
        "2:bash": "Alt+Shift+2",
        "3:bash": "Alt+Shift+3",
    }

    store.set_sequences(shortcuts.CLOSE_PANE, ["Ctrl+Alt+Shift+K"])
    store.set_sequences(shortcuts.MOVE_PANE_NEW_TAB, [])
    menu.refresh()
    assert shown(menu)["Close"] == "Ctrl+Alt+Shift+K"
    assert shown(menu)["Move to New Tab"] == ""


@pytest.mark.parametrize("spelling", [0, 1])
def test_the_keyboard_moves_a_pane_to_a_numbered_tab(tabs, qtbot, spelling) -> None:
    """Whether Qt reports the digit or the symbol above it."""
    first = terminal(tabs)
    moved = split(tabs, qtbot)
    second, third = terminal(tabs), terminal(tabs)
    tabs.setCurrentIndex(0)

    def move_to(slot: int) -> list[list]:
        press(tabs, qtbot, shortcuts.move_pane_to_slot_action(slot), spelling)
        assert tabs.active_pane() is moved
        return [panes(tabs, i) for i in range(tabs.count())]

    assert move_to(5) == [[first, moved], [second], [third]]  # No such tab.
    assert move_to(0) == [[first, moved], [second], [third]]  # Already there.
    assert move_to(1) == [[first], [second, moved], [third]]
    assert move_to(shortcuts.LAST_TAB_SLOT) == [[first], [second], [third, moved]]
    assert move_to(0) == [[first, moved], [second], [third]]


@pytest.mark.parametrize("spelling", [0, 1])
def test_ctrl_goes_to_a_tab_and_alt_takes_the_pane(
    tabs, qtbot, monkeypatch, spelling
) -> None:
    monkeypatch.setattr(shortcuts, "IS_MAC", False)
    tabs._install_shortcuts()
    first = terminal(tabs)
    moved = split(tabs, qtbot)
    second = terminal(tabs)
    tabs.setCurrentIndex(0)

    press(tabs, qtbot, shortcuts.tab_slot_action(1), spelling)
    assert tabs.currentIndex() == 1
    assert [panes(tabs, i) for i in range(2)] == [[first, moved], [second]]

    press(tabs, qtbot, shortcuts.tab_slot_action(0), spelling)
    tabs.activate_pane(moved)
    press(tabs, qtbot, shortcuts.move_pane_to_slot_action(1), spelling)
    assert tabs.currentIndex() == 1
    assert [panes(tabs, i) for i in range(2)] == [[first], [second, moved]]


def test_the_menu_offers_only_what_is_possible(tabs, qtbot) -> None:
    menu = PaneMenu("Pane", tabs)
    qtbot.addWidget(menu)

    def enabled() -> set[str]:
        menu.refresh()
        return {name(a) for a in menu.actions() if a.text() and a.isEnabled()}

    assert enabled() == set()
    terminal(tabs)
    alone = {
        "New Pane",
        "Split Right",
        "Split Down",
        "Browser Right",
        "Browser Down",
        "Rename...",
        "Full Screen",
        "Minimize",
        "Layout",
        "Close",
    }
    assert enabled() == alone

    tabs.split_active(kind=PANE_BROWSER, url="about:blank")
    qtbot.wait(20)
    assert enabled() == {
        "New Pane",
        "Split Right",
        "Split Down",
        "Terminal Right",
        "Terminal Down",
        "Move Left",
        "Move to New Tab",
        "Rename...",
        "Maximize",
        "Full Screen",
        "Minimize",
        "Layout",
        "Close",
    }

    terminal(tabs, "zsh")
    assert enabled() == alone | {"Move to Tab"}
    assert [name(a) for a in menu._tab_menu.actions()] == ["0:bash"]
    menu._tab_menu.actions()[0].trigger()
    assert tabs.count() == 1
    assert len(panes(tabs)) == 3


def test_right_clicking_a_name_asks_for_the_menu(tabs, qtbot) -> None:
    """The only right-click route in a browser, whose page has its own menu."""
    terminal(tabs)
    browser = tabs.split_active(kind=PANE_BROWSER, url="about:blank")
    qtbot.wait(20)
    tabs.focus_pane_in_direction(-1, 0)

    pos = browser._strip_rect().center().toPoint()
    mouse(browser, PRESS, pos, Qt.MouseButton.RightButton)
    with qtbot.waitSignal(tabs.context_menu_requested, timeout=1000) as blocker:
        QApplication.sendEvent(
            browser,
            QContextMenuEvent(
                QContextMenuEvent.Reason.Mouse, pos, browser.mapToGlobal(pos)
            ),
        )

    assert blocker.args == [browser.mapToGlobal(pos)]
    assert tabs.active_pane() is browser


def click(pane, pos: QPoint) -> None:
    mouse(pane, PRESS, pos)
    mouse(pane, RELEASE, pos)


def test_the_x_closes_that_pane_and_leaves_the_keyboard_alone(tabs, qtbot) -> None:
    terminal(tabs)
    browser = tabs.split_active(kind=PANE_BROWSER, url="about:blank")
    working_in = split(tabs, qtbot)
    assert tabs.active_pane() is working_in

    click(browser, browser._button_rects()["close"].center().toPoint())
    qtbot.waitUntil(lambda: len(panes(tabs)) == 2, timeout=2000)

    assert browser not in panes(tabs)
    assert tabs.active_pane() is working_in


def test_sliding_off_the_x_does_not_close(tabs, qtbot) -> None:
    first = terminal(tabs)
    second = split(tabs, qtbot)

    mouse(second, PRESS, second._button_rects()["close"].center().toPoint())
    mouse(second, RELEASE, second._strip_rect().center().toPoint())
    qtbot.wait(50)

    assert panes(tabs) == [first, second]


def test_a_pane_alone_in_its_tab_has_an_x_too(tabs, qtbot) -> None:
    only, other = terminal(tabs), terminal(tabs)
    tabs.setCurrentIndex(0)
    click(only, only._button_rects()["close"].center().toPoint())
    qtbot.waitUntil(lambda: tabs.count() == 1, timeout=1000)
    assert panes(tabs) == [other]


def test_dragging_a_lone_pane_joins_it_to_another_tab(tabs, qtbot) -> None:
    moved, target = terminal(tabs), terminal(tabs)
    tabs.setCurrentIndex(0)
    bar = tabs.tabBar()

    # It has a tab of its own already, so that is not offered.
    beside = QPoint(tabs.width() - 100, bar.height() // 2)
    assert tabs._pane_drag.drop_at(moved, beside) is None
    drag(tabs, moved, beside)
    assert tabs.count() == 2

    drag(tabs, moved, bar.mapTo(tabs, bar.tabRect(1).center()))
    assert tabs.count() == 1
    assert panes(tabs) == [target, moved]


def grid(tabs, qtbot, columns_first: bool) -> list[list]:
    """Two rows of three panes, as nested splits made in either order."""
    along, across = (
        (SIDE_BY_SIDE, STACKED) if columns_first else (STACKED, SIDE_BY_SIDE)
    )
    lines, per_line = (3, 2) if columns_first else (2, 3)
    heads = [terminal(tabs)]
    for _ in range(lines - 1):
        heads.append(split(tabs, qtbot, along))
    filled = []
    for head in heads:
        tabs.activate_pane(head)
        filled.append(
            [head] + [split(tabs, qtbot, across) for _ in range(per_line - 1)]
        )
    if columns_first:
        return [list(row) for row in zip(*filled)]
    return filled


@pytest.mark.parametrize("columns_first", [True, False])
@pytest.mark.parametrize("nudge", [0, 25, -25])
def test_a_grid_is_walked_one_pane_at_a_time(tabs, qtbot, columns_first, nudge) -> None:
    """Dividers in different columns rarely line up to the pixel, and the
    far pane lining up better must not make it the neighbour."""
    rows = grid(tabs, qtbot, columns_first)
    # Shift the divider of the middle line of panes only.
    splitter = rows[0][1].parentWidget()
    sizes = splitter.sizes()
    splitter.setSizes([sizes[0] + nudge, sizes[1] - nudge, *sizes[2:]])
    qtbot.wait(20)

    for row in rows:
        tabs.activate_pane(row[0])
        assert [tabs.focus_pane_in_direction(1, 0) for _ in range(2)] == row[1:]
        assert tabs.focus_pane_in_direction(1, 0) is None
        assert [tabs.focus_pane_in_direction(-1, 0) for _ in range(2)] == row[1::-1]


@pytest.mark.parametrize("sideways", [True, False])
def test_a_split_middle_is_not_skipped(tabs, qtbot, sideways) -> None:
    """Full-size panes either side of a divided one line up perfectly with
    each other, but they are not neighbours."""
    along, across = (SIDE_BY_SIDE, STACKED) if sideways else (STACKED, SIDE_BY_SIDE)
    forward, back = ((1, 0), (-1, 0)) if sideways else ((0, 1), (0, -1))
    first = terminal(tabs)
    middle = split(tabs, qtbot, along)
    last = split(tabs, qtbot, along)
    tabs.activate_pane(middle)
    other_half = split(tabs, qtbot, across)
    halves = {middle, other_half}

    tabs.activate_pane(first)
    assert tabs.focus_pane_in_direction(*forward) in halves
    assert tabs.focus_pane_in_direction(*forward) is last
    assert tabs.focus_pane_in_direction(*back) in halves
    assert tabs.focus_pane_in_direction(*back) is first
    # And from the other half as well.
    tabs.activate_pane(other_half)
    assert tabs.focus_pane_in_direction(*forward) is last


def test_a_pane_that_loads_late_does_not_take_the_keyboard_back(tabs, qtbot) -> None:
    """Splitting twice in a row, before the first page has loaded."""
    opened = [terminal(tabs)]
    opened += [split(tabs, qtbot) for _ in range(3)]
    qtbot.waitUntil(lambda: all(p._script_loaded for p in opened), timeout=10000)
    qtbot.wait(100)

    assert tabs.active_pane() is opened[-1]
    assert opened[-1].isAncestorOf(QApplication.focusWidget())
